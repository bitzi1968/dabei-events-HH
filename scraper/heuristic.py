"""Notlösung für Seiten ohne strukturierte Daten.

Sucht wiederkehrende Blöcke (gleiche CSS-Klasse), die jeweils ein Datum und einen
Link/Titel enthalten. Die häufigste Block-Sorte gewinnt.
"""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from dates import parse_german, parse_iso, to_iso

CLASS_HINT = re.compile(r"event|veranstalt|termin|show|concert|konzert|programm|program|gig|teaser|card|item|entry|post|row|list", re.I)
TITLE_SEL = "h1, h2, h3, h4, h5, .title, [class*=title], [class*=headline], [class*=name], strong"


def _signature(el: Tag) -> str:
    return el.name + "." + ".".join(sorted(el.get("class", []))[:3])


def _block_date(el: Tag):
    t = el.find("time")
    if t and t.get("datetime"):
        dt = parse_iso(t["datetime"])
        if dt:
            # Uhrzeit ggf. aus Text ergänzen
            if dt.hour == 0 and dt.minute == 0:
                alt = parse_german(el.get_text(" ", strip=True))
                if alt and alt.date() == dt.date():
                    return alt
            return dt
    for attr in ("data-date", "data-start", "data-datetime", "content"):
        node = el.find(attrs={attr: True})
        if node:
            dt = parse_iso(node[attr]) if re.match(r"\d{4}-\d{2}-\d{2}", node[attr]) else None
            if dt:
                return dt
    return parse_german(el.get_text(" ", strip=True)[:400])


TITLE_PRIORITY = ["h1, h2, h3, h4, h5", "[class*=title], [class*=headline], [class*=Title]",
                  "[class*=name], [class*=artist]", "a", "strong, b"]
RE_NOISE = re.compile(r"^[»›>\s]*(tickets?|karten( kaufen)?|infos?|mehr( infos?| erfahren)?|details|merken|buchen|ausverkauft|restkarten|uhr|"
                      r"weiterlesen|zum (stück|event|ticket)|termine|jetzt.*|tickets? (kaufen|sichern)|wiederaufnahme.*|premiere|"
                      r"großes haus|kleines haus|studio|foyer|bühne)[«‹<\s.!]*$", re.I)


def _is_title_like(text: str) -> bool:
    if len(text) < 3 or RE_NOISE.match(text):
        return False
    if parse_german(text) and len(text) < 30:
        return False
    if re.fullmatch(r"[\d:.\s]+(uhr)?", text, re.I):
        return False
    return True


def _pick_title(el: Tag) -> Tag | None:
    for sel in TITLE_PRIORITY:
        for node in el.select(sel):
            if _is_title_like(node.get_text(" ", strip=True)):
                return node
    return None


def _block_title(el: Tag) -> tuple[str, str | None]:
    node = _pick_title(el)
    title = node.get_text(" ", strip=True) if node else ""
    link = None
    a = (node.find("a", href=True) if node else None) or el.find("a", href=True)
    if el.name == "a" and el.get("href"):
        link = el["href"]
    elif a:
        link = a["href"]
        if not title and _is_title_like(a.get_text(" ", strip=True)):
            title = a.get_text(" ", strip=True)
    return title, link


def extract(soup: BeautifulSoup, base_url: str, min_hits: int = 3) -> list[dict]:
    groups: dict[str, list[Tag]] = defaultdict(list)
    for el in soup.find_all(["article", "li", "div", "a", "section", "tr"]):
        cls = " ".join(el.get("class", []))
        if not CLASS_HINT.search(cls) and el.name not in ("article", "tr"):
            continue
        text_len = len(el.get_text(" ", strip=True))
        if text_len < 8 or text_len > 1500:
            continue
        groups[_signature(el)].append(el)

    best: list[dict] = []
    for sig, els in groups.items():
        found = []
        for el in els:
            dt = _block_date(el)
            if not dt:
                continue
            title, link = _block_title(el)
            title = re.sub(r"\s+", " ", title).strip()
            if not title or len(title) < 3 or len(title) > 200:
                continue
            if parse_german(title) and len(title) < 25:
                continue  # Titel ist nur ein Datum
            found.append({
                "title": title,
                "start": to_iso(dt),
                "url": urljoin(base_url, link) if link else base_url,
                "description": "",
                "sold_out": bool(re.search(r"ausverkauft|sold ?out", el.get_text(" ", strip=True), re.I)),
                "_confidence": "heuristic",
            })
        if len(found) >= min_hits and len(found) > len(best):
            best = found
    return best


RE_TIME_TOKEN = re.compile(r"^(?:ab\s*|beginn:?\s*)?([01]?\d|2[0-3])[:.]([0-5]\d)(?:\s*[-–]\s*\d{1,2}[:.]\d{2})?\s*(?:uhr)?\s*,?$", re.I)
RE_WEEKDAY = re.compile(r"^(mo|di|mi|do|fr|sa|so|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\.?,?$", re.I)


def extract_stream(soup: BeautifulSoup, base_url: str, title: str = "before", skip: str | None = None,
                   carry_date: bool = False, fixed_title: str | None = None, max_len: int = 60) -> list[dict]:
    """Liest den sichtbaren Text als Folge von Bausteinen.

    title="before": Titel steht vor dem Datum (z. B. "Stück | 17.12.2026 · 20:00 Uhr")
    title="after":  Titel steht nach Datum/Uhrzeit
    carry_date:     Datum steht als Tagesüberschrift, jede Uhrzeit darunter ist eine Vorstellung
    skip:           Regex für Bausteine, die kein Titel sind (z. B. Saalnamen)
    """
    for t in soup(["script", "style", "svg", "noscript", "head", "nav", "footer"]):
        t.decompose()
    tokens = [" ".join(x.split()) for x in soup.get_text("\n", strip=True).split("\n")]
    tokens = [t for t in tokens if t]
    rx_skip = re.compile(skip, re.I) if skip else None

    def is_date(tok):
        return len(tok) <= max_len and bool(re.search(r"\d", tok)) and parse_german(tok) is not None

    def usable(tok):
        if RE_TIME_TOKEN.match(tok) or RE_WEEKDAY.match(tok) or is_date(tok):
            return False
        if rx_skip and rx_skip.search(tok):
            return False
        return _is_title_like(tok) and len(tok) <= 160

    def find_title(i, direction):
        rng = range(i - 1, max(-1, i - 5), -1) if direction == "before" else range(i + 1, min(len(tokens), i + 7))
        for j in rng:
            if direction == "after" and (is_date(tokens[j]) or (carry_date and RE_TIME_TOKEN.match(tokens[j]))):
                return None
            if usable(tokens[j]):
                return tokens[j]
        return None

    events, cur = [], None
    for i, tok in enumerate(tokens):
        dt = None
        if is_date(tok):
            dt = parse_german(tok)
            if dt and dt.hour == 0 and dt.minute == 0:
                for nxt in tokens[i + 1:i + 3]:
                    m = RE_TIME_TOKEN.match(nxt.lstrip("· "))
                    if m:
                        dt = dt.replace(hour=int(m[1]), minute=int(m[2]))
                        break
            cur = dt
            if carry_date:
                continue
        elif carry_date and cur is not None:
            m = RE_TIME_TOKEN.match(tok)
            if not m:
                continue
            dt = cur.replace(hour=int(m[1]), minute=int(m[2]))
        if dt is None:
            continue
        name = fixed_title or find_title(i, title)
        if not name:
            continue
        events.append({"title": name, "start": to_iso(dt), "url": base_url, "description": "",
                       "_confidence": "stream"})
    return events

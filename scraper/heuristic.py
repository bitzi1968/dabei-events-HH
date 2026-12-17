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
RE_NOISE = re.compile(r"^(tickets?|karten|info|mehr|details|merken|buchen|ausverkauft|restkarten|uhr|jetzt.*)$", re.I)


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
        if not title:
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

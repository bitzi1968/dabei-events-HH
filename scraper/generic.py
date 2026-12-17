"""Generische Event-Erkennung: schema.org JSON-LD, Microdata und iCal.

Viele Spielstätten (WordPress-Plugins wie "The Events Calendar", Ticket-Shops,
Theater-CMS) liefern strukturierte Daten mit. Dann braucht es keinen eigenen Parser.
"""
from __future__ import annotations

import html
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from dates import parse_iso, to_iso

EVENT_TYPES = {
    "event", "musicevent", "theaterevent", "comedyevent", "danceevent",
    "educationevent", "literaryevent", "screeningevent", "socialevent",
    "festival", "exhibitionevent", "visualartsevent", "childrensevent",
}


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("name") or value.get("@value") or ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def _types(obj) -> set[str]:
    t = obj.get("@type", [])
    if isinstance(t, str):
        t = [t]
    return {str(x).lower().split("/")[-1] for x in t}


def _walk(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from _walk(item)
    elif isinstance(obj, dict):
        yield obj
        for key in ("@graph", "itemListElement", "item", "subEvent", "event", "events"):
            if key in obj:
                yield from _walk(obj[key])


def _image(value) -> str | None:
    if not value:
        return None
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl")
    return str(value) if value else None


def _onsale(value) -> str | None:
    """Vorverkaufsstart aus schema.org Offer (availabilityStarts / validFrom)."""
    offers = value if isinstance(value, list) else [value] if value else []
    for o in offers:
        if isinstance(o, dict):
            v = o.get("availabilityStarts") or o.get("validFrom")
            if v:
                return to_iso(parse_iso(str(v)))
    return None


def _offers(value) -> tuple[str | None, str | None, bool]:
    """Gibt (ticket_url, preis, ausverkauft) zurück."""
    if not value:
        return None, None, False
    offers = value if isinstance(value, list) else [value]
    url, price, sold_out = None, None, False
    prices = []
    for o in offers:
        if not isinstance(o, dict):
            continue
        url = url or o.get("url")
        p = o.get("price") or o.get("lowPrice")
        if p not in (None, "", "0", 0):
            prices.append(str(p))
        avail = str(o.get("availability", "")).lower()
        if "soldout" in avail:
            sold_out = True
    if prices:
        cur = next((o.get("priceCurrency") for o in offers if isinstance(o, dict) and o.get("priceCurrency")), "EUR")
        price = f"ab {min(prices, key=lambda x: float(re.sub(r'[^0-9.]', '', x.replace(',', '.')) or 0))} {cur}".replace("EUR", "€")
    return url, price, sold_out


def from_jsonld(soup: BeautifulSoup, base_url: str) -> list[dict]:
    events = []
    for script in soup.find_all("script", type=re.compile("ld\\+json", re.I)):
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            try:
                data = json.loads(re.sub(r"[\x00-\x1f]", " ", raw))
            except json.JSONDecodeError:
                continue
        for obj in _walk(data):
            if not (_types(obj) & EVENT_TYPES):
                continue
            start = parse_iso(str(obj.get("startDate", "")))
            if not start:
                continue
            ticket_url, price, sold_out = _offers(obj.get("offers"))
            status = str(obj.get("eventStatus", "")).lower()
            url = obj.get("url") or ticket_url or base_url
            performers = obj.get("performer") or []
            if isinstance(performers, dict):
                performers = [performers]
            events.append({
                "title": _text(obj.get("name")),
                "start": to_iso(start),
                "end": to_iso(parse_iso(str(obj.get("endDate", "")))) if obj.get("endDate") else None,
                "url": urljoin(base_url, str(url)),
                "ticket_url": urljoin(base_url, str(ticket_url)) if ticket_url else None,
                "description": _text(obj.get("description"))[:500],
                "image": _image(obj.get("image")),
                "price": price,
                "onsale": _onsale(obj.get("offers")),
                "sold_out": sold_out,
                "cancelled": "cancelled" in status,
                "performers": [_text(p) for p in performers if isinstance(p, dict)][:8],
                "schema_type": sorted(_types(obj))[0],
            })
    return events


def from_microdata(soup: BeautifulSoup, base_url: str) -> list[dict]:
    events = []
    for node in soup.select('[itemtype*="schema.org"][itemtype*="Event"]'):
        def prop(name):
            el = node.find(attrs={"itemprop": name})
            if not el:
                return None
            return el.get("content") or el.get("datetime") or el.get("href") or el.get_text(" ", strip=True)
        start = parse_iso(prop("startDate") or "")
        if not start:
            continue
        events.append({
            "title": _text(prop("name")),
            "start": to_iso(start),
            "url": urljoin(base_url, prop("url") or base_url),
            "description": _text(prop("description"))[:500],
        })
    return events


def find_ical_links(soup: BeautifulSoup, base_url: str) -> list[str]:
    links = []
    for a in soup.find_all(["a", "link"], href=True):
        href = a["href"]
        if re.search(r"(\.ics(\?|$)|ical=1|/ical/|webcal:|outlook-ical)", href, re.I):
            links.append(urljoin(base_url, href.replace("webcal://", "https://")))
    return list(dict.fromkeys(links))


def from_ical(text: str, base_url: str) -> list[dict]:
    events = []
    unfolded = re.sub(r"\r?\n[ \t]", "", text)
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, re.S):
        fields = {}
        for line in block.strip().splitlines():
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key.split(";")[0].upper()] = value.strip()
        raw_start = fields.get("DTSTART", "")
        start = None
        if raw_start:
            start = parse_iso(raw_start.replace("Z", "+00:00") if "T" in raw_start else raw_start)
        if not start:
            continue
        unesc = lambda s: s.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";")
        events.append({
            "title": unesc(fields.get("SUMMARY", "")),
            "start": to_iso(start),
            "url": fields.get("URL") or base_url,
            "description": unesc(fields.get("DESCRIPTION", ""))[:500],
        })
    return events

"""Ausstellungen der Kunstmeile-Häuser (kunstmeile-hamburg.de/ausstellungen).

Eine Seite listet alle Häuser. Welches Haus gemeint ist, steht im Link:
/haeuser/<haus>/ausstellungen/<ausstellung>. Die Seite zeigt nur laufende Ausstellungen.
"""
from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from dates import parse_german, to_iso

URL = "https://kunstmeile-hamburg.de/ausstellungen"
_items: list[dict] | None = None  # einmal laden, für alle Häuser nutzen


def parse(page: str) -> list[dict]:
    out = []
    for art in BeautifulSoup(page, "lxml").select(".spotlight__item"):
        link = art.select_one("a[href*='/haeuser/']")
        title = art.select_one(".spotlight__item__title")
        when = art.select_one(".spotlight__item__text__date")
        if not (link and title and when):
            continue
        parts = re.split(r"\s*[–—-]\s*", when.get_text(strip=True))
        if len(parts) != 2:
            continue  # ohne Laufzeit (z. B. Dauerausstellung)
        start, end = (parse_german(p) for p in parts)
        house = re.search(r"/haeuser/([^/]+)/", link["href"])
        if not (start and end and house):
            continue
        out.append({
            "house": house[1],
            "title": " ".join(title.get_text().replace("\u00ad", "").split()),
            "start": to_iso(start),
            # letzter Tag zählt bis Mitternacht mit
            "end": to_iso(end + timedelta(hours=23, minutes=59)),
            "url": urljoin(URL, link["href"]),
            "_category": "ausstellung",
        })
    return out


def scrape(venue: dict, fetch) -> list[dict]:
    global _items
    if _items is None:
        items = parse(fetch.get(URL, strip=True))
        if not items:
            raise ValueError("keine Ausstellungen erkannt, Seitenaufbau geändert?")
        _items = items
    return [i for i in _items if i["house"] == venue["house"]]

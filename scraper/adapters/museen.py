"""Ausstellungen von den Seiten einzelner Museen.

In venues.yaml wählt `site` den Parser. Die Historischen Museen (shmh) listen mehrere Häuser auf einer
Seite, dort steht in `house` der Name des Hauses, wie er auf der Seite erscheint.
"""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from dates import parse_range, to_iso

_pages: dict[str, BeautifulSoup] = {}  # jede Seite nur einmal laden


def _soup(url: str, fetch) -> BeautifulSoup:
    if url not in _pages:
        _pages[url] = BeautifulSoup(fetch.get(url, strip=True), "lxml")
    return _pages[url]


def _text(node) -> str:
    return " ".join(node.get_text(" ").replace("\u00ad", "").split()) if node else ""


def _item(title: str, subtitle: str, when: str, url: str, description: str = "") -> dict | None:
    start, end = parse_range(when)
    if not title or not (start or end):
        return None
    return {
        "title": title, "subtitle": subtitle or None, "description": description or None,
        "start": to_iso(start), "end": to_iso(end), "url": url, "_category": "ausstellung",
    }


def shmh(venue: dict, fetch) -> list[dict]:
    out, seen = [], 0
    for part in ("aktuell", "ausblick"):
        url = f"https://www.shmh.de/ausstellungen/standort/alle/{part}/"
        for post in _soup(url, fetch).select(".post-teaser"):
            seen += 1
            link = post.select_one(".title a")
            when = post.select_one(".exhibition-dates, .presentation-dates")
            if not link or not when or _text(link.select_one(".meta-title")) != venue["house"]:
                continue  # anderes Haus oder Dauerausstellung (ohne Laufzeit)
            title = " ".join("".join(link.find_all(string=True, recursive=False)).replace("\u00ad", "").split())
            out.append(_item(title, _text(link.select_one(".sub-title")), _text(when), urljoin(url, link["href"]),
                             _text(post.select_one("p"))))
    if not seen:
        raise ValueError("keine Ausstellungen erkannt, Seitenaufbau geändert?")
    return out


def markk(venue: dict, fetch) -> list[dict]:
    url = "https://markk-hamburg.de/ausstellungen/"
    teasers = _soup(url, fetch).select("a.exhibition_teaser")
    if not teasers:
        raise ValueError("keine Ausstellungen erkannt, Seitenaufbau geändert?")
    return [_item(_text(a.select_one("h2 .content")), _text(a.select_one("h2 .content ~ span")),
                  _text(a.select_one("h2 .subheadline")), urljoin(url, a["href"]), _text(a.select_one("p")))
            for a in teasers]


def barlach(venue: dict, fetch) -> list[dict]:
    url = "https://www.barlach-haus.de/ausstellungen/"
    teasers = _soup(url, fetch).select("a.teasermain__container")
    if not teasers:
        raise ValueError("keine Ausstellungen erkannt, Seitenaufbau geändert?")
    return [_item(_text(a.select_one(".teasermain__title")), _text(a.select_one(".teasermain__subtitle")),
                  _text(a.select_one(".teasermain__desc:not(.teasermain__subtitle)")), urljoin(url, a["href"]),
                  _text(a.select_one(".teasermain__pretitle")))
            for a in teasers]


def scrape(venue: dict, fetch) -> list[dict]:
    parser = {"shmh": shmh, "markk": markk, "barlach": barlach}[venue["site"]]
    return [x for x in parser(venue, fetch) if x]

"""Spielpläne Hamburger Hallensport-Teams (Basketball, Handball, Volleyball) von hessenschau.de-Ergebnisseiten."""
from __future__ import annotations

from bs4 import BeautifulSoup


def scrape(venue: dict, fetch) -> list[dict]:
    out = []
    for url in venue["program"]:
        soup = BeautifulSoup(fetch.get(url), "lxml")
        out += parse(soup, url, venue)
    return out


def parse(soup, url, venue) -> list[dict]:
    return []  # Struktur wird nach dem ersten Abruf ergänzt

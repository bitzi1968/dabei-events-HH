"""Ausstellungen der Kunstmeile-Häuser (kunstmeile-hamburg.de/ausstellungen)."""
from __future__ import annotations

URL = "https://kunstmeile-hamburg.de/ausstellungen"


def scrape(venue: dict, fetch) -> list[dict]:
    fetch.get(URL, strip=True)
    return []

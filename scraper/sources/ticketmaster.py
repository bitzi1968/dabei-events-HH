"""Ticketmaster Discovery API als zusätzliche Quelle (kostenlos, ca. 5.000 Abfragen/Tag).

Braucht die Umgebungsvariable TICKETMASTER_API_KEY (GitHub-Secret). Ohne Key wird nichts abgefragt.
Doku: https://developer.ticketmaster.com/products-and-docs/apis/discovery-api/v2/
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

API = "https://app.ticketmaster.com/discovery/v2/events.json"
SKIP_SEGMENTS = {"sports"}
SKIP_GENRES = {"sport", "fußball", "football", "eishockey", "basketball", "handball"}


def _norm(s: str) -> str:
    s = (s or "").lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _slug(s: str) -> str:
    return _norm(s).replace(" ", "-")[:40] or "unbekannt"


def fetch_raw(api_key: str, city: str, now: datetime, months: int = 12, session=None) -> list[dict]:
    """Holt Events monatsweise, damit das Paging-Limit (1.000 Treffer je Abfrage) nicht greift."""
    session = session or requests.Session()
    out = []
    start = now.replace(minute=0, second=0, microsecond=0)
    for m in range(months):
        a = start + timedelta(days=30 * m)
        b = start + timedelta(days=30 * (m + 1))
        page = 0
        while True:
            params = {
                "apikey": api_key, "city": city, "countryCode": "DE", "locale": "*",
                "size": 200, "page": page, "sort": "date,asc",
                "startDateTime": a.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "endDateTime": b.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            r = session.get(API, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(2)
                continue
            r.raise_for_status()
            data = r.json()
            out += data.get("_embedded", {}).get("events", [])
            info = data.get("page", {})
            page += 1
            if page >= info.get("totalPages", 0) or (page + 1) * 200 > 1000:
                break
            time.sleep(0.25)  # max. 5 Anfragen/Sekunde
        time.sleep(0.25)
    return out


def to_events(raw: list[dict], venues: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    """Wandelt API-Daten in Events um. Gibt (events, neue_venues) zurück."""
    known = {_norm(v["name"]): v for v in venues}
    known_alias = {}
    for v in venues:
        for part in re.split(r"\s*[&/]\s*", v["name"]):
            if len(part) > 4:
                known_alias[_norm(part)] = v
    new_venues: dict[str, dict] = {}
    events = []
    for ev in raw:
        cls = (ev.get("classifications") or [{}])[0]
        segment = _norm((cls.get("segment") or {}).get("name", ""))
        genre = _norm((cls.get("genre") or {}).get("name", ""))
        if segment in SKIP_SEGMENTS or genre in SKIP_GENRES:
            continue
        start = ev.get("dates", {}).get("start", {})
        if not start.get("localDate"):
            continue
        local = start["localDate"] + ("T" + start["localTime"][:5] if start.get("localTime") else "")
        tm_venue = ((ev.get("_embedded") or {}).get("venues") or [{}])[0]
        vname = tm_venue.get("name") or "Hamburg"
        nv = _norm(vname)
        venue = known.get(nv) or known_alias.get(nv)
        if not venue:
            venue = next((v for k, v in {**known, **known_alias}.items() if k and (k in nv or nv in k)), None)
        if venue:
            vid = venue["id"]
        else:
            vid = "tm-" + _slug(vname)
            new_venues.setdefault(vid, {
                "id": vid, "name": vname, "url": tm_venue.get("url") or "https://www.ticketmaster.de/",
                "categories": [], "size": None, "district": (tm_venue.get("address") or {}).get("line1"),
                "resale": None, "source": "ticketmaster",
            })
        if "music" in segment:
            cat = "musik"
        elif "comedy" in genre or "kabarett" in genre:
            cat = "comedy"
        elif "arts" in segment or "theatre" in segment:
            cat = "buehne"
        else:
            cat = None
        prices = ev.get("priceRanges") or []
        price = None
        if prices and prices[0].get("min"):
            price = f"ab {prices[0]['min']:.0f} €".replace(".", ",")
        status = (ev.get("dates", {}).get("status", {}) or {}).get("code", "")
        sales = ev.get("sales") or {}
        onsale = (sales.get("public") or {}).get("startDateTime")
        presales = sorted(p.get("startDateTime") for p in (sales.get("presales") or []) if p.get("startDateTime"))
        images = sorted(ev.get("images") or [], key=lambda i: i.get("width", 0))
        events.append({
            "title": ev.get("name", "").strip(),
            "start": local,
            "url": ev.get("url"),
            "ticket_url": ev.get("url"),
            "price": price,
            "onsale": onsale,
            "presale": presales[0] if presales else None,
            "sold_out": False,
            "cancelled": status == "cancelled",
            "description": " · ".join(x for x in [(cls.get("genre") or {}).get("name"), (cls.get("subGenre") or {}).get("name")]
                                      if x and x.lower() not in ("undefined", "other")),
            "image": images[len(images) // 2]["url"] if images else None,
            "_venue_id": vid,
            "_category": cat,
            "_source": "ticketmaster",
        })
    return events, new_venues


def enabled() -> bool:
    return bool(os.environ.get("TICKETMASTER_API_KEY"))

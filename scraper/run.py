#!/usr/bin/env python3
"""Sammelt Veranstaltungen aller Spielstätten aus venues.yaml.

Aufruf:
  python scraper/run.py                      # alles live abfragen
  python scraper/run.py --only knust,logo    # nur bestimmte Spielstätten
  python scraper/run.py --save-snapshots     # HTML zusätzlich in debug/snapshots ablegen
  python scraper/run.py --offline            # aus debug/snapshots lesen (zum Entwickeln)
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import ssl

import requests
import yaml
from requests.adapters import HTTPAdapter
from bs4 import BeautifulSoup, Comment

sys.path.insert(0, str(Path(__file__).parent))

import generic  # noqa: E402
import heuristic  # noqa: E402
from categorize import categorize  # noqa: E402
from dates import TZ, parse_iso  # noqa: E402
from sources import ticketmaster  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data"
SNAP = ROOT / "debug" / "snapshots"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36 dabei-events-hh/0.1 (private, nicht-kommerziell)")


KEEP_ATTRS = {"class", "id", "href", "datetime", "itemprop"}


def strip_page(text: str) -> str:
    """Nur Struktur und sichtbarer Text, ohne Skripte und Datenattribute.

    Manche Seiten liefern eigene Zugangsschlüssel mit aus. Die gehören nicht in dieses öffentliche Repo
    (GitHub lehnt den Push dann auch ab).
    """
    soup = BeautifulSoup(text, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "template", "iframe"]):
        tag.decompose()
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()
    for tag in soup.find_all(True):
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in KEEP_ATTRS}
        if "href" in tag.attrs:
            tag["href"] = tag["href"].split("?")[0]
    return str(soup)


class LegacyTLSAdapter(HTTPAdapter):
    """Für Server mit alten Cipher-Suites. Zertifikate werden weiterhin geprüft."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


class Fetcher:
    def __init__(self, offline: bool, save: bool):
        self.offline = offline
        self.save = save
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.5"})

    @staticmethod
    def _snap_name(url: str) -> Path:
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", url.split("://", 1)[-1])[:120]
        return SNAP / f"{slug}.html"

    def get(self, url: str, strip: bool = False) -> str:
        path = self._snap_name(url)
        if self.offline:
            if not path.exists():
                raise FileNotFoundError(f"kein Snapshot für {url}")
            return path.read_text(encoding="utf-8", errors="replace")
        last_err = None
        for attempt in range(3):
            try:
                r = self.session.get(url, timeout=30)
                r.raise_for_status()
                if not r.encoding or r.encoding.lower() == "iso-8859-1":
                    r.encoding = r.apparent_encoding
                text = r.text
                if self.save:
                    SNAP.mkdir(parents=True, exist_ok=True)
                    path.write_text(strip_page(text) if strip else text, encoding="utf-8")
                time.sleep(1)  # höflich bleiben
                return text
            except requests.exceptions.SSLError as e:
                last_err = e
                if "CERTIFICATE_VERIFY_FAILED" not in str(e) and not getattr(self, "_legacy", False):
                    self.session.mount("https://", LegacyTLSAdapter())
                    self._legacy = True
                    continue
                break
            except requests.RequestException as e:
                last_err = e
                time.sleep(2 * (attempt + 1))
        raise last_err


def scrape_venue(venue: dict, fetch: Fetcher) -> tuple[list[dict], str]:
    """Gibt (events, methode) zurück."""
    if venue.get("adapter"):
        mod = importlib.import_module(f"adapters.{venue['adapter']}")
        return mod.scrape(venue, fetch), f"adapter:{venue['adapter']}"

    events, method, errors = [], "", []
    for url in venue["program"]:
        try:
            page = fetch.get(url)
        except Exception as e:  # noqa: BLE001
            errors.append(e)
            continue
        soup = BeautifulSoup(page, "lxml")
        if venue.get("stream") is not None:
            found = heuristic.extract_stream(soup, url, **(venue["stream"] or {}))
            events += found
            method = "stream"
            continue
        found = generic.from_jsonld(soup, url)
        if found:
            events += found
            method = "jsonld"
            continue
        found = generic.from_microdata(soup, url)
        if found:
            events += found
            method = "microdata"
            continue
        for ical in generic.find_ical_links(soup, url)[:2]:
            try:
                found = generic.from_ical(fetch.get(ical), url)
            except Exception:  # noqa: BLE001
                found = []
            if found:
                events += found
                method = "ical"
                break
        if found:
            continue
        found = heuristic.extract(soup, url)
        if found:
            events += found
            method = "heuristic"
    if errors and not events and len(errors) == len(venue["program"]):
        raise errors[0]
    return events, method or "none"


# Kategorien, die manche Kalender (z. B. hamburg-tourism.de) an den Titel hängen
RE_CAT_SUFFIX = re.compile(r"\s+(Konzerte & Musik|Theater & Bühnenkunst|Musical & Shows|Sport & Bewegung|Motorsport|"
                           r"Comedy & Kabarett|Lesungen|Vorträge & Diskussionsrunden|Party & Clubbing|Kinder & Familie|"
                           r"Ausstellungen|Feste & Märkte|Führungen|Film & Kino)$")


def _iso_or_none(value) -> str | None:
    dt = parse_iso(value) if value else None
    return dt.isoformat(timespec="minutes") if dt else None


def stamp_first_seen(events: list[dict], prev_payload: dict | None, now: datetime) -> str:
    """Merkt sich, seit wann ein Event bekannt ist. Gibt das Basisdatum (erster Lauf) zurück."""
    today = now.date().isoformat()
    seen, baseline, known = {}, None, set()
    if prev_payload:
        baseline = prev_payload.get("baseline")
        known = {v["id"] for v in prev_payload.get("venues", [])}
        for e in prev_payload.get("events", []):
            if e.get("first_seen"):
                seen[e["id"]] = e["first_seen"]
                seen.setdefault(_series_key(e), e["first_seen"])
    if not baseline:
        baseline = today  # erster Lauf mit Tracking: alles Bekannte zählt nicht als neu
    for e in events:
        # Kommt ein ganzer Ort neu dazu, ist sein bestehendes Programm keine Neuankündigung
        fallback = today if e["venue"] in known or e.get("source") == "ticketmaster" else baseline
        e["first_seen"] = seen.get(e["id"]) or seen.get(_series_key(e)) or fallback
    return baseline


def _series_key(e: dict) -> str:
    # gleiche Vorstellung, die nur leicht verschoben wurde, gilt nicht als neu
    return f"{e['venue']}|{e['title'].lower()}|{e['start'][:7]}"


def normalize(raw: list[dict], venue: dict, now: datetime) -> list[dict]:
    out, seen = [], set()
    horizon = now + timedelta(days=540)
    for ev in raw:
        title = RE_CAT_SUFFIX.sub("", (ev.get("title") or "").strip()).strip()
        start = parse_iso(ev.get("start") or "")
        # "bis 27. Juni": Beginn unbekannt, läuft aber schon. Fester Platzhalter, damit die ID gleich bleibt
        start_known = bool(start)
        if not start and ev.get("_category") == "ausstellung" and ev.get("end"):
            start = datetime(2026, 1, 1, tzinfo=TZ)
        if not title or not start:
            continue
        end = parse_iso(ev.get("end") or "") if ev.get("end") else None
        # Ausstellungen ohne Enddatum ("ab 4.2.") laufen, solange die Quelle sie als aktuell führt
        open_end = ev.get("_category") == "ausstellung" and not end
        # Laufende Mehrtages-Events behalten, vergangene verwerfen
        if (not open_end and (end or start + timedelta(hours=4)) < now) or start > horizon:
            continue
        key = (title.lower(), start.isoformat())
        if key in seen:
            continue
        seen.add(key)
        category, tags = categorize(ev, venue)
        if ev.get("_category"):
            category = ev["_category"]
        ev_id = hashlib.sha1(f"{venue['id']}|{start.isoformat()}|{title.lower()}".encode()).hexdigest()[:12]
        out.append({
            "id": ev_id,
            "title": title,
            "subtitle": ev.get("subtitle") or None,
            "venue": venue["id"],
            "start": start.isoformat(timespec="minutes"),
            "end": end.isoformat(timespec="minutes") if end else None,
            **({} if start_known else {"start_known": False}),
            "has_time": not (start.hour == 0 and start.minute == 0),
            "category": category,
            "tags": tags,
            "url": ev.get("url") or venue["url"],
            "ticket_url": ev.get("ticket_url"),
            "price": ev.get("price"),
            "onsale": _iso_or_none(ev.get("onsale")),
            "presale": _iso_or_none(ev.get("presale")),
            "sold_out": bool(ev.get("sold_out")),
            "cancelled": bool(ev.get("cancelled")),
            "description": (ev.get("description") or "")[:400] or None,
            "image": ev.get("image"),
            "performers": ev.get("performers") or [],
            "source": ev.get("_source") or "venue",
        })
    # Termine ohne Uhrzeit verwerfen, wenn dieselbe Vorstellung mit Uhrzeit vorliegt
    timed = {(e["title"].lower(), e["start"][:10]) for e in out if e["has_time"]}
    return [e for e in out if e["has_time"] or (e["title"].lower(), e["start"][:10]) not in timed]


def _tokens(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-zäöüß0-9]{4,}", title.lower())}


def merge_extra(all_events: list[dict], extra: list[dict], venues: dict, now: datetime) -> int:
    """Fügt Events aus Zusatzquellen hinzu, ohne Doppelte (gleicher Ort, gleicher Tag, ähnlicher Titel)."""
    index: dict[tuple, list[dict]] = {}
    for e in all_events:
        index.setdefault((e["venue"], e["start"][:10]), []).append(e)
    added = 0
    for raw in extra:
        venue = venues[raw["_venue_id"]]
        norm = normalize([raw], venue, now)
        if not norm:
            continue
        ev = norm[0]
        same_day = index.get((ev["venue"], ev["start"][:10]), [])
        toks = _tokens(ev["title"])
        dup = next((o for o in same_day if toks & _tokens(o["title"]) or o["title"].lower() == ev["title"].lower()), None)
        if dup:
            dup["ticket_url"] = dup.get("ticket_url") or ev["ticket_url"]
            dup["price"] = dup.get("price") or ev["price"]
            continue
        all_events.append(ev)
        index.setdefault((ev["venue"], ev["start"][:10]), []).append(ev)
        added += 1
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="Komma-getrennte Venue-IDs")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--save-snapshots", action="store_true")
    args = ap.parse_args()

    config = yaml.safe_load((ROOT / "scraper" / "venues.yaml").read_text(encoding="utf-8"))
    venues = [v for v in config["venues"] if v.get("enabled", True)]
    if args.only:
        wanted = set(args.only.split(","))
        venues = [v for v in venues if v["id"] in wanted]

    previous = {}
    prev_payload = None
    prev_file = OUT / "events.json"
    if prev_file.exists():
        try:
            prev_payload = json.loads(prev_file.read_text(encoding="utf-8"))
            for ev in prev_payload["events"]:
                previous.setdefault(ev["venue"], []).append(ev)
        except (json.JSONDecodeError, KeyError):
            prev_payload = None

    fetch = Fetcher(offline=args.offline, save=args.save_snapshots)
    now = datetime.now(TZ)
    all_events, status = [], []
    for venue in venues:
        t0 = time.time()
        try:
            raw, method = scrape_venue(venue, fetch)
            events = normalize(raw, venue, now)
            error = None
        except Exception as e:  # noqa: BLE001
            events, method, error = [], "error", f"{type(e).__name__}: {e}"
            traceback.print_exc()
        kept_old = False
        if not events and previous.get(venue["id"]):
            # Bei Fehlern alte (noch nicht vergangene) Daten behalten
            events = [e for e in previous[venue["id"]]
                      if (e["category"] == "ausstellung" and not e.get("end"))
                      or parse_iso(e.get("end") or e["start"]) >= now - timedelta(hours=4)]
            kept_old = bool(events)
        all_events += events
        status.append({
            "venue": venue["id"], "method": method, "count": len(events),
            "error": error, "kept_previous": kept_old, "seconds": round(time.time() - t0, 1),
        })
        flag = "OK " if events and not kept_old else "-- "
        print(f"{flag}{venue['id']:<22} {method:<18} {len(events):>4} events" + (f"  [{error}]" if error else ""), flush=True)

    # ---------- Zusatzquelle: Ticketmaster ----------
    extra_venues: dict[str, dict] = {}
    if ticketmaster.enabled() and not args.offline and not args.only:
        t0 = time.time()
        try:
            raw = ticketmaster.fetch_raw(os.environ["TICKETMASTER_API_KEY"], config.get("city", "Hamburg"), now)
            tm_events, extra_venues = ticketmaster.to_events(raw, config["venues"])
            all_venues = {v["id"]: v for v in config["venues"]} | extra_venues
            added = merge_extra(all_events, tm_events, all_venues, now)
            status.append({"venue": "ticketmaster", "method": "api", "count": added, "error": None,
                           "kept_previous": False, "seconds": round(time.time() - t0, 1)})
            print(f"OK ticketmaster           api               {added:>4} neue Events ({len(raw)} geladen)")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            status.append({"venue": "ticketmaster", "method": "error", "count": 0, "error": f"{type(e).__name__}: {e}",
                           "kept_previous": False, "seconds": round(time.time() - t0, 1)})
    elif previous:
        # Ohne Key/offline: Ticketmaster-Events aus dem letzten Lauf behalten
        for evs in previous.values():
            all_events += [e for e in evs if e.get("source") == "ticketmaster"
                           and parse_iso(e["start"]) >= now - timedelta(hours=4)]
        if prev_file.exists():
            try:
                extra_venues = {v["id"]: v for v in json.loads(prev_file.read_text(encoding="utf-8"))["venues"]
                                if v.get("source") == "ticketmaster"}
            except (json.JSONDecodeError, KeyError):
                pass

    if args.only and prev_file.exists():
        # Teil-Lauf: andere Spielstätten aus der alten Datei übernehmen
        done = {v["id"] for v in venues}
        for vid, evs in previous.items():
            if vid not in done:
                all_events += [e for e in evs if e.get("source") != "ticketmaster"]

        try:  # Abrufstatus der übrigen Orte behalten
            old = json.loads((OUT / "status.json").read_text(encoding="utf-8"))["venues"]
            status = [x for x in old if x["venue"] not in done] + status
        except (OSError, json.JSONDecodeError, KeyError):
            pass

    all_events.sort(key=lambda e: (e["start"], e["title"]))
    baseline = stamp_first_seen(all_events, prev_payload, now)
    venue_meta = [
        {k: v.get(k) for k in ("id", "name", "url", "categories", "size", "district", "resale")}
        for v in config["venues"]
    ]
    used = {e["venue"] for e in all_events}
    venue_meta += [v for v in extra_venues.values() if v["id"] in used]
    OUT.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated": now.isoformat(timespec="minutes"),
        "city": config.get("city", "Hamburg"),
        "baseline": baseline,
        "venues": venue_meta,
        "events": all_events,
    }
    (OUT / "events.json").write_text(json.dumps(payload, ensure_ascii=False, indent=0), encoding="utf-8")
    (OUT / "status.json").write_text(json.dumps({"generated": payload["generated"], "venues": status},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for s in status if s["count"])
    print(f"\n{len(all_events)} Events aus {ok}/{len(status)} Spielstätten.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

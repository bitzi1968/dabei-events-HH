#!/usr/bin/env python3
"""Liest die Programme aller Hamburger Kinos und schreibt docs/data/kino.json.

  python kino/scrape.py                 # alles abrufen
  python kino/scrape.py --only zeise    # einzelne Kinos (übrige bleiben unverändert)
  python kino/scrape.py --snap DIR      # Antworten zusätzlich ablegen
  python kino/scrape.py --offline DIR   # aus abgelegten Antworten lesen
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import requests
import yaml
from protego import Protego

sys.path.insert(0, str(Path(__file__).parent))
import quellen  # noqa: E402
from bewertung import ergaenzen  # noqa: E402
from titel import gruppieren  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "kino.json"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36 dabei-events-hh/0.1 (private, nicht-kommerziell)")
MAX_TAGE = 120


class Abruf:
    def __init__(self, snap: Path | None, offline: Path | None):
        self.snap, self.offline = snap, offline
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
        self.robots: dict[str, Protego] = {}
        self._browser = None

    def _datei(self, url: str) -> str:
        return re.sub(r"[^a-zA-Z0-9]+", "_", url.split("://")[1])[:90] + "_" + hashlib.md5(url.encode()).hexdigest()[:6] + ".txt"

    def erlaubt(self, url: str) -> bool:
        """robots.txt der Website beachten."""
        u = urlsplit(url)
        basis = f"{u.scheme}://{u.netloc}"
        if basis not in self.robots:
            r = self.s.get(basis + "/robots.txt", timeout=20)
            self.robots[basis] = Protego.parse(r.text if r.ok else "")
        return self.robots[basis].can_fetch(url, "dabei-events-hh")

    def _ablegen(self, url: str, text: str):
        if self.snap:
            self.snap.mkdir(parents=True, exist_ok=True)
            (self.snap / self._datei(url)).write_text(text, encoding="utf-8")

    def get(self, url: str) -> str:
        if self.offline:
            return (self.offline / self._datei(url)).read_text(encoding="utf-8")
        if not self.erlaubt(url):
            raise PermissionError(f"robots.txt untersagt {url}")
        for versuch in range(3):
            try:
                r = self.s.get(url, timeout=30)
                r.raise_for_status()
                break
            except requests.RequestException:
                if versuch == 2:
                    raise
                time.sleep(3 * (versuch + 1))
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding
        self._ablegen(url, r.text)
        time.sleep(1)
        return r.text

    def cinemaxx(self, url: str, nr: int) -> list[dict]:
        """Die Seite lädt ihr Programm erst im Browser nach. Wir öffnen sie normal und rufen die angezeigten Tage ab."""
        if self.offline:
            return json.loads((self.offline / self._datei(url)).read_text(encoding="utf-8"))
        if not self.erlaubt(url):
            raise PermissionError(f"robots.txt untersagt {url}")
        if not self._browser:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(channel="chrome")
        seite = self._browser.new_page(user_agent=UA, locale="de-DE", timezone_id="Europe/Berlin")
        try:
            muster = f"showingDates?cinemaId={nr}"
            with seite.expect_response(lambda r: muster in r.url and r.ok, timeout=45000) as antwort:
                seite.goto(url, timeout=45000, wait_until="domcontentloaded")
            tage = [d["showingDate"] for d in antwort.value.json()["result"] if d["hasShowings"]]
            out = []
            for t in tage:
                out.append(seite.evaluate(
                    "async u => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); }",
                    f"/api/microservice/showings/cinemas/{nr}/films?showingDate={t}&minEmbargoLevel=3&includesSession=true&includeSessionAttributes=true"))
                seite.wait_for_timeout(700)
        finally:
            seite.close()
        self._ablegen(url, json.dumps(out, ensure_ascii=False))
        return out

    def ende(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()


def pruefen(roh: list[dict], heute: date) -> list[dict]:
    """Nur vollständige, plausible Vorstellungen, ohne Doppelte."""
    out, gesehen = [], set()
    for v in roh:
        titel = re.sub(r"\s+", " ", v.get("titel") or "").strip()
        try:
            start = datetime.fromisoformat(v["start"])
        except ValueError:
            continue
        if not titel or not heute <= start.date() <= heute + timedelta(days=MAX_TAGE):
            continue
        schluessel = (v["start"], titel.lower(), v.get("fassung"), v.get("url"))
        if schluessel not in gesehen:
            gesehen.add(schluessel)
            lang = v.get("minuten") or 0
            out.append({**v, "titel": titel, "minuten": lang if 10 <= lang <= 400 else None})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--snap", type=Path)
    ap.add_argument("--offline", type=Path)
    ap.add_argument("--heute", help="JJJJ-MM-TT, nur zum Entwickeln")
    args = ap.parse_args()
    jetzt = datetime.now(quellen.TZ)
    heute = date.fromisoformat(args.heute) if args.heute else jetzt.date()
    kinos = yaml.safe_load((Path(__file__).parent / "kinos.yaml").read_text(encoding="utf-8"))
    alt = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"cinemas": [], "raw": []}
    alt_kino = {c["id"]: c for c in alt["cinemas"]}
    only = {x.strip() for x in args.only.split(",") if x.strip()}

    f = Abruf(args.snap, args.offline)
    alle, liste = [], []
    for k in kinos:
        kid = str(k["id"])
        vorher = alt_kino.get(kid, {})
        eintrag = {x: k[x] for x in ("name", "short", "district", "address", "url") if x in k} | {"id": kid, "updated": vorher.get("updated")}
        if k["quelle"] == "filmstarts":
            eintrag["today_only"] = True
        if k.get("selten"):
            eintrag["rare"] = True
        neu, fehler = [], None
        if not only or kid in only:
            try:
                neu = pruefen(getattr(quellen, k["quelle"])(k, f, heute), heute)
            except Exception as e:  # ein Kino darf den Lauf nicht abbrechen
                traceback.print_exc()
                fehler = f"{type(e).__name__}: {str(e)[:160]}"
        if neu:
            eintrag["updated"] = jetzt.isoformat(timespec="minutes")
        else:  # Fehler oder nichts gefunden: bisheriges Programm behalten
            neu = pruefen(alt_shows(alt, kid), heute)
        if fehler:
            eintrag["error"] = fehler
        eintrag["until"] = max((v["start"][:10] for v in neu), default=None)
        liste.append(eintrag)
        alle += [{**v, "kino": kid} for v in neu]
        print(f"{kid:18} {len(neu):4} bis {eintrag['until']} {fehler or ''}")
    f.ende()

    filme, shows = gruppieren(alle)
    ergaenzen(filme, f, heute)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    daten = {"generated": jetzt.isoformat(timespec="minutes"), "cinemas": sorted(liste, key=lambda c: c["name"].lower()), "films": filme,
             # [Film, Kino, Start, Fassung, Zusatz, Link, ausverkauft]
             "shows": shows}
    OUT.write_text(json.dumps(daten, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(shows)} Vorstellungen, {len(filme)} Filme")
    return 0 if shows else 1


def alt_shows(alt: dict, kid: str) -> list[dict]:
    filme = {x["id"]: x for x in alt.get("films", [])}
    return [{"start": s[2], "titel": filme[s[0]]["title"], "fassung": s[3], "reihe": s[4].replace("3D", "").strip(" ·"), "drei_d": "3D" in s[4],
             "url": s[5], "ausverkauft": bool(s[6]), "minuten": filme[s[0]].get("min"), "fsk": filme[s[0]].get("fsk")}
            for s in alt.get("shows", []) if s[1] == kid]


if __name__ == "__main__":
    sys.exit(main())

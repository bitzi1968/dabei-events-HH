"""Bewertungen, Kritik und Trailer zu den Filmen, Quelle: filmstarts.de.

kino/filme.json merkt sich die bekannten Filme der Quelle und das zuletzt Gelesene,
damit jede Filmseite nur alle paar Tage abgerufen wird.
"""
from __future__ import annotations

import base64
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

from titel import schluessel, untertitel_weg

BASIS = "https://www.filmstarts.de"
MERKER = Path(__file__).parent / "filme.json"
STADT = "/kinoprogramm/lander-126006/"  # alle Hamburger Kinos
LISTEN = ("/filme-imkino/kinostart/", "/filme-imkino/vorpremiere/", "/filme-vorschau/de/")
MAX_SEITEN = 25
MIN_STIMMEN = 5      # darunter sagt der Schnitt der Zuschauer nichts aus
NEU_NACH = 3         # Tage bis zum erneuten Lesen einer Filmseite
VERGESSEN_NACH = 200


def ziel(tag) -> str:
    """Linkziel, auch wenn die Seite es base64-kodiert in der CSS-Klasse führt."""
    if tag.get("href"):
        return tag["href"]
    for c in tag.get("class", []):
        if c.startswith("ACr"):
            try:
                return base64.b64decode(c.replace("ACr", "") + "==").decode("utf-8")
            except ValueError:
                pass
    return ""


def minuten(text: str) -> int | None:
    m = re.search(r"(?:(\d+) Std\.)?\s*(?:(\d+) Min\.)?", text[m0.start():]) if (m0 := re.search(r"\d+ (?:Std|Min)\.", text)) else None
    return int(m[1] or 0) * 60 + int(m[2] or 0) if m else None


def liste_lesen(html: str) -> tuple[dict[str, dict], int]:
    """Filme einer Übersichtsseite und die Zahl der Seiten."""
    s, out = BeautifulSoup(html, "lxml"), {}
    for karte in s.select(".entity-card"):
        t = karte.select_one(".meta-title-link")
        m = re.fullmatch(r"/kritiken/(\d+)\.html", ziel(t)) if t else None
        if not m:
            continue
        titel = [t.get_text(" ", strip=True)]
        for x in karte.select(".meta-body-item"):
            o = re.match(r"Originaltitel:?\s*(.+)", x.get_text(" ", strip=True))
            if o and o[1] not in titel:
                titel.append(o[1])
        info = karte.select_one(".meta-body-info")
        out[m[1]] = {"titel": titel, "min": minuten(info.get_text(" ", strip=True)) if info else None}
    seiten = [int(m[1]) for x in s.select(".pagination *") if (m := re.search(r"[?&]page=(\d+)", ziel(x)))]
    return out, max(seiten, default=1)


def film_lesen(html: str, nr: str) -> dict:
    s, film = BeautifulSoup(html, "lxml"), {}
    for x in s.select('script[type="application/ld+json"]'):
        try:
            j = json.loads(x.string or "", strict=False)
        except ValueError:
            continue
        for k in j.get("@graph", [j]) if isinstance(j, dict) else []:
            if k.get("@type") == "Movie" and f"/{nr}.html" in (k.get("url") or k.get("@id") or ""):
                film = k
    d = {"url": f"{BASIS}/kritiken/{nr}.html"}
    if m := re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?", film.get("duration") or ""):
        d["min"] = int(m[1] or 0) * 60 + int(m[2] or 0) or None
    for r in s.select(".rating-item"):  # „Filmstarts 4,5“; der erste Block gehört zum Film selbst
        if m := re.match(r"Filmstarts (\d,\d)$", r.get_text(" ", strip=True)):
            d["fs"] = float(m[1].replace(",", "."))
            break
    wertung = film.get("aggregateRating") or {}
    if (wertung.get("ratingCount") or 0) >= MIN_STIMMEN:
        d["zu"], d["zun"] = round(float(wertung["ratingValue"]), 1), wertung["ratingCount"]
    links = [(ziel(x), x.get_text(" ", strip=True)) for x in s.select("a[href], [class*=ACr]")]
    if any(z == f"/kritiken/{nr}/kritik.html" for z, _ in links):
        d["kritik"] = f"{BASIS}/kritiken/{nr}/kritik.html"
    trailer = [(z, t) for z, t in links if re.fullmatch(rf"/kritiken/{nr}/trailer/\d+\.html", z)]
    if trailer:  # am liebsten die deutsche Fassung
        d["trailer"] = BASIS + next((z for z, t in trailer if re.search(r"Trailer.*\bDF$", t)), trailer[0][0])
    return d


def verzeichnis(abruf, merker: dict, heute: date):
    """Einmal am Tag nachsehen, welche Filme die Quelle gerade führt."""
    def merken(pfad: str, hh: bool) -> int:
        filme, seiten = liste_lesen(abruf.get(BASIS + pfad))
        for nr, x in filme.items():
            alt = merker["bekannt"].get(nr, {})
            merker["bekannt"][nr] = {"titel": x["titel"], "min": x["min"] or alt.get("min"), "hh": hh or alt.get("hh", False), "am": heute.isoformat()}
        return seiten

    def versuch(pfad: str, hh: bool) -> int:
        try:
            return merken(pfad, hh)
        except Exception as e:
            print(f"  filmstarts {pfad}: {type(e).__name__}: {str(e)[:120]}")
            return 0

    for pfad in LISTEN:
        for n in range(2, min(versuch(pfad, False), MAX_SEITEN) + 1):
            versuch(f"{pfad}?page={n}", False)
    s = BeautifulSoup(abruf.get(BASIS + STADT), "lxml")
    for pfad in sorted({z for x in s.select("a[href], [class*=ACr]") if re.fullmatch(r"/kinoprogramm/kino/\w+/", z := ziel(x))}):
        versuch(pfad, True)
    grenze = (heute - timedelta(days=VERGESSEN_NACH)).isoformat()
    merker["bekannt"] = {nr: x for nr, x in merker["bekannt"].items() if x["am"] >= grenze}
    merker["stand"] = heute.isoformat()


def zuordnen(filme: list[dict], bekannt: dict[str, dict]) -> dict[str, str]:
    """Film-ID der App -> Nummer bei der Quelle. Im Zweifel lieber keine Zuordnung als eine falsche."""
    ganz, kurz = defaultdict(set), defaultdict(set)
    for nr, x in bekannt.items():
        for t in x["titel"]:
            ganz[schluessel(t)].add(nr)
            if u := untertitel_weg(t):
                kurz[u].add(nr)
    out = {}
    for f in filme:
        s, u, m = schluessel(f["title"]), untertitel_weg(f["title"]), f.get("min")

        def abstand(nr):
            b = bekannt[nr].get("min")
            return abs(b - m) if b and m else None

        # Gleicher Titel: Die Länge darf nicht widersprechen. Ohne Länge nur bei Hamburger Kinos oder mehreren Wörtern
        # und nur, wenn es genau einen solchen Film gibt.
        passend = [nr for nr in ganz[s] if (abstand(nr) is not None and abstand(nr) <= 8)]
        if not passend:
            offen = [nr for nr in ganz[s] if abstand(nr) is None]
            passend = offen if len(ganz[s]) == 1 and (" " in s or any(bekannt[nr]["hh"] for nr in offen)) else []
        if not passend:  # Untertitel fehlt auf einer Seite: nur mit passender Länge
            passend = [nr for nr in kurz[s] | (ganz[u] if u else set()) if (abstand(nr) is not None and abstand(nr) <= 4)]
        if passend:
            out[f["id"]] = min(passend, key=lambda nr: (abstand(nr) if abstand(nr) is not None else 99, not bekannt[nr]["hh"], int(nr)))
    return out


def ergaenzen(filme: list[dict], abruf, heute: date):
    """Hängt an jeden zugeordneten Film „info“ mit Bewertungen und Links."""
    merker = json.loads(MERKER.read_text(encoding="utf-8")) if MERKER.exists() else {"stand": "", "bekannt": {}, "gelesen": {}}
    if merker["stand"] != heute.isoformat():
        try:
            verzeichnis(abruf, merker, heute)
        except Exception as e:
            print(f"  filmstarts-Verzeichnis: {type(e).__name__}: {str(e)[:160]}")
    paare = zuordnen(filme, merker["bekannt"])
    faellig = (heute - timedelta(days=NEU_NACH)).isoformat()
    fehler = 0
    for f in filme:
        nr = paare.get(f["id"])
        if not nr:
            continue
        alt = merker["gelesen"].get(nr)
        if (not alt or alt["am"] <= faellig) and fehler < 5:
            try:
                alt = merker["gelesen"][nr] = {"am": heute.isoformat(), **film_lesen(abruf.get(f"{BASIS}/kritiken/{nr}.html"), nr)}
            except Exception as e:
                fehler += 1
                print(f"  filmstarts {nr} {f['title']}: {type(e).__name__}: {str(e)[:120]}")
        # Die Filmseite kennt die Länge oft besser als die Liste: widerspricht sie, war es ein anderer Film
        if alt and not (alt.get("min") and f.get("min") and abs(alt["min"] - f["min"]) > 8):
            f["info"] = {k: v for k, v in alt.items() if k not in ("am", "min")}
    merker["gelesen"] = {nr: x for nr, x in merker["gelesen"].items() if nr in merker["bekannt"]}
    MERKER.write_text(json.dumps(merker, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    mit = [f["info"] for f in filme if "info" in f]
    print(f"{len(mit)} von {len(filme)} Filmen zugeordnet, {sum('fs' in i for i in mit)} mit Redaktionswertung, "
          f"{sum('zu' in i for i in mit)} mit Zuschauerwertung, {sum('kritik' in i for i in mit)} mit Kritik, {sum('trailer' in i for i in mit)} mit Trailer")

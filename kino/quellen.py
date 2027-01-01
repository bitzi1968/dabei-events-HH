"""Ein Leser je Kino-Website. Jede Funktion liefert eine Liste von Vorstellungen als dict:
start (ISO, Ortszeit ohne Zone), titel, fassung ("" = deutsch, "OmU", "OV", "OmeU", auch mit Sprache),
optional url (Tickets/Infos), minuten, fsk, reihe (z. B. Preview, Sneak), ausverkauft, drei_d.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

TZ = ZoneInfo("Europe/Berlin")
MONATE = {m: i + 1 for i, m in enumerate("januar februar märz april mai juni juli august september oktober november dezember".split())}


def soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "lxml")


def txt(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def zahl(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text or "")
    return int(m.group(1)) if m else None


def jahr_ergaenzen(tag: int, monat: int, heute: date) -> date:
    """Programme nennen oft nur Tag und Monat. Liegt das weit zurück, ist das nächste Jahr gemeint."""
    d = date(heute.year, monat, tag)
    return date(heute.year + 1, monat, tag) if d < heute - timedelta(days=60) else d


def fassung(text: str) -> str:
    """Sprachangabe der Kinos auf wenige einheitliche Kürzel bringen."""
    t = (text or "").lower()
    if re.search(r"omeu|englische untertitel|untertitel: englisch|mit engl\w* ut", t):
        return "OmeU"
    if re.search(r"om[dh]?u\b|deutsche untertitel|original\w*[ -]*(?:version |fassung )?mit (?:deutschen )?untertitel|untertitel: deutsch|mit (?:deutschen )?untertiteln", t):
        return "OmU"
    if re.search(r"\bov\b|originalversion|originalfassung|\bof\b", t):
        return "OV"
    return ""


# ---------- einzelne Websites ----------

def ftbj(k, f, heute):
    """Blankeneser Kino, Elbe, Koralle, Studio: gleiche Website-Software."""
    out = []
    for t in soup(f.get(k["url"])).select(".ftbj-schedule-teaser"):
        titel = txt(t.select_one(".ftbj-flagged-headline-text")) or txt(t.select_one("h2"))
        meta = txt(t.select_one(".ftbj-schedule-teaser-meta"))
        for tag in t.select("[data-play-date]"):
            for a in tag.select(".ftbj-show"):
                zeit = txt(a.select_one(".ftbj-show-time"))
                if re.fullmatch(r"\d\d:\d\d", zeit):
                    rest = txt(tag.select_one(".ftbj-schedule-shows-day-show")) if len(tag.select(".ftbj-show")) == 1 else txt(a)
                    out.append({"start": f"{tag['data-play-date']}T{zeit}", "titel": titel, "fassung": fassung(rest.split(zeit)[-1]),
                                "drei_d": "3D" in rest.split(zeit)[-1], "url": urljoin(k["url"], a["href"]),
                                "minuten": zahl(r"(\d+) Min", meta), "fsk": zahl(r"FSK (\d+)", meta)})
    return out


def k3001(k, f, heute):
    out, tag = [], None
    for e in soup(f.get(k["url"])).select("h2.day, .teaserMovie.spielplan"):
        if e.name == "h2":
            m = re.search(r"(\d+)\.(\d+)\.", txt(e))
            tag = jahr_ergaenzen(int(m[1]), int(m[2]), heute) if m else None
        elif tag:
            info, a = txt(e.select_one(".info")), e.select_one(".reservieren a")
            out.append({"start": f"{tag}T{txt(e.select_one('.time'))}", "titel": txt(e.select_one("h2")), "fassung": fassung(info),
                        "url": a["href"] if a else None, "minuten": zahl(r"(\d+) Min", info), "reihe": txt(e.select_one(".reihe"))})
    return out


def abaton(k, f, heute):
    out = []
    for e in soup(f.get(k["url"])).select(".tageins"):
        v = {i["name"]: i.get("value", "").strip().strip("'") for i in e.select("input[name]")}
        if not v.get("VTag") or not re.fullmatch(r"\d\d:\d\d", v.get("VZeit", "")):
            continue
        t, m, j = v["VTag"].split(".")
        a, info = e.select_one(".prg_tick a"), e.select_one("a[href*='page.pl?page=']")
        out.append({"start": f"{j}-{m}-{t}T{v['VZeit']}", "titel": v.get("VTitel", ""), "fassung": fassung(v.get("VVers", "")),
                    "url": a["href"] if a else urljoin(k["url"], info["href"]) if info else None, "reihe": txt(e.select_one(".clm_kino")).strip("\x96– ")})
    return out


def premiumkino(k, f, heute):
    d = json.loads(f.get(f"https://backend.premiumkino.de/v1/de/{k['mandant']}/program"))
    filme = {m["id"]: m for m in d["movies"]}
    out = []
    for p in d["performances"]:
        m = filme.get(p["movieId"], {})
        sprache = p.get("language") or ""
        v = fassung(sprache + " " + p["title"])
        if not v and "Sprache:" in sprache and "Deutsch" not in sprache:
            v = "OV"
        out.append({"start": p["begin"][:16], "titel": p["title"], "fassung": v, "url": f"{k['url']}film/{p['slug']}",
                    "minuten": m.get("minutes"), "fsk": p.get("rating")})
    return out


def bmovie(k, f, heute):
    out = []
    for tr in soup(f.get(k["url"])).select("#tabelle tr[id^=tag]"):
        m = re.fullmatch(r"tag(\d\d)(\d\d)", tr["id"])
        if not m:
            continue
        tag = jahr_ergaenzen(int(m[1]), int(m[2]), heute)
        for z in tr.select(".tm-programm-tabelle-content tr"):
            if txt(z.select_one(".tm-programm-typ")).lower() != "film":
                continue
            reihe, _, titel = txt(z.select_one(".tm-programm-titel")).rpartition(": ")
            a = z.select_one(".tm-programm-link a")
            # Reihen stehen in normaler Schreibung vor dem groß geschriebenen Titel
            if reihe and reihe.upper() == reihe:
                titel, reihe = f"{reihe}: {titel}", ""
            out.append({"start": f"{tag}T{txt(z.select_one('.tm-programm-uhrzeit'))}", "titel": titel, "reihe": reihe,
                        "url": urljoin(k["url"], a["href"]) if a else None})
    return out


def fux(k, f, heute):
    zeilen = [txt(p) for p in soup(f.get(k["url"])).select("p") if txt(p)]
    out = []
    for i, z in enumerate(zeilen[:-1]):
        m = re.fullmatch(r"\w\w\.? (\d+)\.(\d+)\.\s*\|\s*(\d+)(?:[.:](\d\d))? Uhr", z)
        if m:
            out.append({"start": f"{jahr_ergaenzen(int(m[1]), int(m[2]), heute)}T{int(m[3]):02d}:{m[4] or '00'}", "titel": zeilen[i + 1],
                        "minuten": zahl(r"(\d+) min", zeilen[i + 2] if i + 2 < len(zeilen) else "")})
    return out


def lichtmess(k, f, heute):
    out = []
    for e in soup(f.get(k["url"])).select(".program-list__el"):
        t, a = e.select_one("time[datetime]"), e.select_one(".program-list__content a")
        syn = txt(e.select_one(".program-list__synopsis"))
        out.append({"start": t["datetime"].replace(" ", "T")[:16], "titel": txt(e.select_one(".program-list__title")), "fassung": fassung(syn),
                    "url": a["href"] if a else None, "minuten": zahl(r"(\d+) ?min", syn)})
    return out


def magazin(k, f, heute):
    out = []
    for tag in soup(f.get(k["url"])).select("[id^=tag-]"):
        for li in tag.select("article > ul > li"):
            zeit, titel = txt(li.select_one("section h2")), txt(li.select_one("h1"))
            if not re.fullmatch(r"\d\d:\d\d", zeit):
                continue
            zusatz, trenner, rest = titel.partition(" – ")  # „Matinée – Filmtitel“
            titel, zusatz = (rest, zusatz) if trenner else (titel, "")
            out.append({"start": f"{tag['id'][4:]}T{zeit}", "titel": titel, "reihe": zusatz, "fassung": fassung(txt(li)[:600]),
                        "minuten": zahl(r"(\d+) Minuten", txt(li)), "url": f"{k['url']}#{tag['id']}"})
    return out


def metropolis(k, f, heute):
    out, zeiger = [], int(datetime(heute.year, heute.month, heute.day, tzinfo=TZ).timestamp() * 1000)
    for _ in range(4):
        d = json.loads(f.get(f"https://www.metropoliskino.de/?eID=lsAjax&type=listFilmDays&data={zeiger}"))
        for tag in d.get("day") or []:
            for s in tag["film"]:
                if "harburg" in (s.get("theme", "") + s.get("shortInfo", "")).lower():
                    continue  # läuft im Planet Harburg
                out.append({"start": f"{tag['data'].replace('|', '-')}T{s['time']}", "titel": txt(soup(s["title"])), "fassung": fassung(s.get("lang", "")),
                            "url": s.get("ticket") or k["url"], "minuten": zahl(r"(\d+) Min", s.get("text", ""))})
        if not d.get("day") or not d.get("nextDate") or d["nextDate"] == zeiger:
            break
        zeiger = d["nextDate"]
    return out


def planet_harburg(k, f, heute):
    """Außenstelle des Metropolis mit einer Vorstellung pro Woche, als Fließtext."""
    s = soup(f.get(k["url"]))
    zeilen = [z.strip() for z in s.get_text("\n").split("\n") if z.strip()]
    out = []
    for i, z in enumerate(zeilen[:-1]):
        m = re.fullmatch(r"\w+tag, (\d+)\.(\d+)\. (\d+)(?:[.:](\d\d))? Uhr", z)
        if m and i:
            out.append({"start": f"{jahr_ergaenzen(int(m[1]), int(m[2]), heute)}T{int(m[3]):02d}:{m[4] or '00'}", "titel": re.sub(r"\s+(DF|OmU|OV|OmeU)$", "", zeilen[i + 1]),
                        "fassung": fassung(zeilen[i + 1]), "minuten": zahl(r"(\d+) min", " ".join(zeilen[i + 1:i + 5]))})
    return out


def passage(k, f, heute):
    out = []
    for teil in soup(f.get(k["programm"])).select(".shows"):
        titel = "h3 a[href*='/FN/'], h4 a[href*='/FN/']"
        kopf = next((p for p in teil.parents if p.select_one(titel)), None)
        if kopf is None:
            continue
        link = kopf.select_one(titel)
        for v in teil.select(".fassung") or [teil]:
            name = txt(v.select_one(".version"))
            for t in v.select("time[datetime]"):
                a = t.find_parent("a")
                out.append({"start": t["datetime"][:16], "titel": txt(link), "fassung": fassung(name), "drei_d": "3D" in name,
                            "url": urljoin(k["url"], (a or link)["href"]), "minuten": zahl(r"(\d+) Min", txt(kopf)), "fsk": zahl(r"FSK ab\s+(\d+)", txt(kopf))})
    return out


def zeise(k, f, heute):
    out = []
    tage = sorted(set(re.findall(r"/tagesprogramm/(\d{4}-\d\d-\d\d)", f.get(k["url"]))))
    for tag in tage:
        for e in soup(f.get(urljoin(k["url"], f"/tagesprogramm/{tag}"))).select(".tagesprogramm"):
            a = e.select_one(".film-description h2 a")
            for b in e.select(".spielplan_button"):
                ticket = b.select_one("a[href]")
                out.append({"start": f"{tag}T{txt(b.select_one('.field--name-start'))}", "titel": txt(a), "fassung": fassung(txt(b.select_one(".show_extras"))),
                            "drei_d": "3D" in txt(b.select_one(".show_extras")), "url": urljoin(k["url"], (ticket or a)["href"])})
    return out


def cineweb(k, f, heute):
    d = json.loads(f.get(k["url"] + "/api/filtered-films"))
    filme = d["films"] if isinstance(d["films"], list) else list(d["films"].values())
    if filme and isinstance(filme[0], dict) and "filmTitle" not in filme[0]:
        filme = [x for g in filme for x in (g.values() if isinstance(g, dict) else g)]
    out = []
    for m in filme:
        for g in m.get("performances") or []:
            for p in (g["performances"].values() if isinstance(g["performances"], dict) else g["performances"]):
                art = " ".join(p.get("releasesCombined") or [])
                out.append({"start": f"{p['date']}T{p['time'][:5]}", "titel": m["filmTitle"], "fassung": fassung(art), "drei_d": "3D" in art,
                            "url": p.get("bookingLink"), "minuten": int(m["length"] or 0) or None, "fsk": zahl(r"(\d+)", str(m.get("fsk") or "")),
                            "ausverkauft": bool(p.get("isSoldOut"))})
    return out


def kinopolis(k, f, heute):
    out = []
    for url in (k["url"], k["url"] + "/woche-2"):
        for m in soup(f.get(url)).select("section.movie"):
            tage = {}
            for n in m.select(".prog-nav__item[data-performance-ids]"):
                t = txt(n.select_one(".prog-nav__day") or n)
                x = re.search(r"(\d\d)\.(\d\d)\.", t)
                tag = heute if "Heute" in t else heute + timedelta(days=1) if "Morgen" in t else jahr_ergaenzen(int(x[1]), int(x[2]), heute) if x else None
                for i in n["data-performance-ids"].strip("[]").split(","):
                    tage[i.strip()] = tag
            titel, specs = txt(m.select_one("h2 a")), txt(m.select_one(".movie__specs"))
            for p in m.select(".prog2__cont[data-performance-id]"):
                tag, a = tage.get(p["data-performance-id"]), p.select_one(".prog2__time")
                knopf = p.select_one("[data-version]")
                arten = knopf["data-version"].lower() if knopf else ""
                sprache = re.search(r"\b(Englisch|Türkisch|Hindi|Polnisch|Ukrainisch|Russisch|Tamil|Telugu|Japanisch|Koreanisch|Arabisch|Französisch|Spanisch|Italienisch)\b", txt(p.select_one(".prog2__tech")))
                if tag and a:
                    v = "OmU" if "omu" in arten else "OV" if '"ov"' in arten else ""
                    out.append({"start": f"{tag}T{txt(a)}", "titel": titel, "fassung": f"{v} {sprache[1]}" if v and sprache and sprache[1] != "Englisch" else v,
                                "drei_d": '"3d"' in arten, "url": urljoin(k["url"], a.get("href") or ""), "minuten": zahl(r"Dauer: (\d+)", specs),
                                "fsk": zahl(r"FSK: ab (\d+)", specs)})
    return out


def cinemaxx(k, f, heute):
    out = []
    for d in f.cinemaxx(k["url"], k["nr"]):
        for m in d.get("result") or []:
            fsk = zahl(r"(\d+)", str((m.get("certificate") or {}).get("name") or ""))
            for g in m["showingGroups"]:
                for s in g["sessions"]:
                    arten = [a["name"] for a in s["attributes"]]
                    sprachen = [a["name"] for a in s["attributes"] if a["attributeType"] == "Language"]
                    v = fassung(" ".join(sprachen))
                    fremd = [re.sub(r"^Sprache | mit .*", "", x) for x in sprachen if not x.startswith("Deutsch") and "Untertitel" not in x.split(" mit ")[0]]
                    if fremd:
                        v = (v or "OV") + ("" if fremd[0] == "Englisch" else " " + fremd[0])
                    out.append({"start": s["startTime"][:16], "titel": m["filmTitle"], "fassung": v, "drei_d": any("3D" in a for a in arten),
                                "url": urljoin(k["url"], s["bookingUrl"]), "minuten": m.get("runningTime"), "fsk": fsk,
                                "ausverkauft": bool(s.get("isSoldOut")), "reihe": "Preview" if "Preview" in arten else ""})
    return out


def filmstarts(k, f, heute):
    """Für Kinos, die selbst keinen Abruf zulassen. Die Seite zeigt nur die nächsten 24 Stunden,
    deshalb übernehmen wir ausschließlich den heutigen Tag und behaupten nichts über die folgenden."""
    out = []
    for m in soup(f.get(f"https://www.filmstarts.de/kinoprogramm/kino/{k['nr']}/")).select(".entity-card-list"):
        info = txt(m.select_one(".meta-body-info"))
        h, mi = zahl(r"(\d+) Std", info), zahl(r"(\d+) Min", info)
        for v in m.select(".showtimes-version"):
            art = txt(v.select_one(".text"))
            for s in v.select("[data-showtime-time]"):
                start = s["data-showtime-time"][:16]
                if start[:10] == str(heute):
                    out.append({"start": start, "titel": txt(m.select_one(".meta-title-link")), "fassung": fassung(art), "drei_d": "3D" in art,
                                "url": k["url"], "minuten": (h or 0) * 60 + (mi or 0) or None,
                                "fsk": zahl(r"FSK ab (\d+)", txt(m.select_one(".certificate")))})
    return out

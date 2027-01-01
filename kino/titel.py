"""Gleiche Filme trotz unterschiedlicher Schreibweise der Kinos zusammenführen."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

# Schreibweisen, die keine Regel trifft: links bereinigter Titel, rechts der gemeinte
GLEICH = {
    "sneak": "sneak preview",
    "the angry birds 3": "angry birds 3",
    "dune 3": "dune part three",
    "dune teil 3": "dune part three",
    "meine frau unsere schwiegertochter und ich": "meine braut unsere schwiegertochter und ich",
}
ZUSATZ = re.compile(
    r"\s*[\[(](?:ov|omu|omeu|omdu|of|df|3d|2d|imax|wa|türk\.?|original\w*|engl\.?\w*|wa:? ?\d{4}|\d{4})\b[^\])]*[\])]"
    r"|\s*[-–|]\s*(?:ov|omu|omeu|omdu|3d|2d)\b.*$|\s+\|\s+.*$"
    r"|\s+(?:ov|omu|omeu|3d|70 ?mm)$"
    r"|\s*\((?:hindi|tamil|telugu|malayalam|punjabi|poln\.?|best of cinema|royal (?:ballet|opera))\)$", re.I)
VORSATZ = re.compile(r"^(?:preview|vorpremiere|ov-preview|premiere|ov|omu|omeu|3d|atmos|70 ?mm|creepy crypt|best of cinema|strickkino|filmfrühstück im magazin)\s*:\s*", re.I)


def anzeige(titel: str) -> str:
    t = ZUSATZ.sub("", titel).strip(" -–:")
    t = VORSATZ.sub("", t)
    t = re.sub(r"^(.{4,}) \1$", r"\1", t)  # „Sneak Preview Sneak Preview“
    return t or titel


def schluessel(titel: str) -> str:
    t = anzeige(titel).lower().replace("ß", "ss").replace("&", " und ")
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    t = re.sub(r"[-–:]\s*der film!?$", "", t)
    t = re.sub(r"(\w) \d(?=:)", r"\1", t)  # „Avengers 5: Doomsday“ = „Avengers: Doomsday“
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return GLEICH.get(t, t)


def untertitel_weg(titel: str) -> str | None:
    """„Lieblingsmenschen - Die außergewöhnliche …“ -> Schlüssel von „Lieblingsmenschen“"""
    m = re.match(r"(.{5,}?)\s*(?: [-–] |: )", anzeige(titel))
    return schluessel(m[1]) if m else None


def gruppieren(vorstellungen: list[dict]) -> tuple[list[dict], list[list]]:
    gruppen = defaultdict(list)
    for v in vorstellungen:
        gruppen[schluessel(v["titel"])].append(v)
    # Langtitel nur dann zum Kurztitel legen, wenn dieser irgendwo allein steht und die Länge passt
    laenge = {s: Counter(v["minuten"] for v in vs if v.get("minuten")).most_common(1) for s, vs in gruppen.items()}
    for s in sorted(gruppen, key=len, reverse=True):
        kurz = untertitel_weg(gruppen[s][0]["titel"])
        if kurz and kurz != s and kurz in gruppen:
            a, b = laenge[s], laenge[kurz]
            if not (a and b) or abs(a[0][0] - b[0][0]) <= 5:
                gruppen[kurz] += gruppen.pop(s)

    filme, shows = [], []
    for s, vs in sorted(gruppen.items()):
        namen = Counter(anzeige(v["titel"]) for v in vs)
        # Häufigste Schreibweise, aber nicht komplett in Großbuchstaben, wenn es eine andere gibt
        name = max(namen, key=lambda n: (n.upper() != n, namen[n]))
        film = {"id": s.replace(" ", "-")[:70] or "film", "title": name}
        for ziel, feld in (("min", "minuten"), ("fsk", "fsk")):
            werte = Counter(v[feld] for v in vs if v.get(feld) is not None)
            if werte:
                film[ziel] = werte.most_common(1)[0][0]
        filme.append(film)
        for v in vs:
            zusatz = " · ".join(x for x in ("3D" if v.get("drei_d") else "", "70 mm" if re.search(r"70 ?mm", v["titel"], re.I) else "", v.get("reihe") or "") if x)
            shows.append([film["id"], v["kino"], v["start"], v.get("fassung") or "", zusatz, v.get("url") or "", 1 if v.get("ausverkauft") else 0])
    shows.sort(key=lambda x: (x[2], x[0], x[1]))
    return filme, shows

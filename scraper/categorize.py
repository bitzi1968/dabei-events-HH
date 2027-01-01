"""Ordnet Events Kategorien und Stil-Tags zu (einfache Stichwortliste)."""
from __future__ import annotations

import re

# Tag -> Stichworte (Kleinschreibung, Regex-Teile)
TAGS = {
    "klassik": [r"sinfonie", r"symphon", r"philharmoni", r"orchester", r"klavierabend", r"streichquartett",
                r"kammermusik", r"beethoven", r"mozart", r"brahms", r"\bbach\b", r"mahler", r"schubert", r"klassik"],
    "oper": [r"\boper\b", r"opera", r"operette", r"libretto"],
    "ballett": [r"ballett", r"ballet"],
    "tanz": [r"\btanz", r"choreograf", r"choreograph", r"\bdance\b"],
    "jazz": [r"\bjazz", r"swing", r"bebop", r"big ?band", r"quartet\b", r"\btrio\b"],
    "neue musik": [r"neue musik", r"zeitgenössisch", r"contemporary music", r"elektroakust"],
    "chor": [r"\bchor\b", r"choir", r"vokalensemble"],
    "weltmusik": [r"weltmusik", r"world music", r"flamenco", r"fado", r"tango", r"klezmer", r"balkan", r"afro"],
    "rock": [r"\brock\b", r"rock'n'roll", r"hard rock", r"stoner"],
    "metal": [r"metal", r"doom", r"hardcore"],
    "punk": [r"\bpunk", r"post-punk", r"emo\b"],
    "indie": [r"\bindie", r"alternative", r"shoegaze", r"dream pop"],
    "pop": [r"\bpop\b", r"popmusik", r"tour 20\d\d"],
    "singer-songwriter": [r"singer.?songwriter", r"liedermacher", r"akustik", r"acoustic", r"unplugged"],
    "folk": [r"\bfolk", r"americana", r"country", r"bluegrass"],
    "elektronisch": [r"techno", r"\bhouse\b", r"electronic", r"elektronisch", r"\bdj\b", r"\bdjs\b", r"ambient", r"drum ?& ?bass", r"rave"],
    "hiphop": [r"hip.?hop", r"\brap\b", r"rapper", r"\bgrime\b"],
    "soul/funk": [r"\bsoul\b", r"\bfunk", r"r&b", r"rnb", r"motown", r"disco"],
    "blues": [r"\bblues"],
    "schlager": [r"schlager"],
    "musical": [r"musical"],
    "theater": [r"schauspiel", r"\bstück\b", r"inszenierung", r"premiere", r"\bregie\b", r"theater"],
    "kabarett": [r"kabarett", r"satire", r"politsatire"],
    "comedy": [r"comedy", r"stand.?up", r"comedian", r"impro"],
    "lesung": [r"lesung", r"liest\b", r"\blesen\b", r"buchpremiere", r"roman", r"literatur", r"poetry slam", r"slam"],
    "vortrag": [r"vortrag", r"vorlesung", r"\btalk\b", r"\bkeynote", r"lecture"],
    "diskussion": [r"diskussion", r"podium", r"gespräch", r"im dialog", r"debatte"],
    "wissenschaft": [r"wissenschaft", r"forschung", r"astronom", r"physik", r"klima", r"\bki\b", r"künstliche intelligenz"],
    "politik": [r"politik", r"demokratie", r"europa", r"gesellschaft"],
    "kinder": [r"kinder", r"familien", r"\bkids\b", r"ab \d jahren"],
    "party": [r"\bparty\b", r"clubnacht", r"\bnight\b", r"tanzabend"],
    "festival": [r"festival"],
    "sport": [r"\bvs\.?\s", r"handball", r"basketball", r"volleyball", r"eishockey", r"bundesliga", r"\bhsv\b", r"\bhch\b",
              r"towers", r"motorsport", r"freestyle", r"darts", r"boxen", r"\bufc\b", r"wrestling", r"tennis"],
}

CATEGORY_FROM_TAGS = {
    "sport": {"sport"},
    "vortrag": {"lesung", "vortrag", "diskussion", "wissenschaft", "politik"},
    "comedy": {"comedy", "kabarett"},
    "buehne": {"theater", "oper", "ballett", "tanz", "musical"},
    "party": {"party", "elektronisch"},
}

# Nur für Ausstellungen, weil Wörter wie "Geschichte" sonst auf fast jedes Theaterstück passen
ART_TAGS = {
    "malerei": [r"maler", r"malerei", r"gemälde", r"\bpaint", r"monet\b", r"picasso", r"impressionis", r"expressionis", r"aquarell"],
    "fotografie": [r"\bfoto", r"photo", r"fotograf"],
    "design": [r"design", r"\bcraft\b", r"kunsthandwerk", r"\bmode\b", r"plakat", r"keramik"],
    "skulptur": [r"skulptur", r"plastik", r"bildhauer", r"sculpt"],
    "gegenwartskunst": [r"gegenwartskunst", r"zeitgenössisch", r"contemporary", r"arbeitsstipendium", r"neue medien", r"21st century"],
    "geschichte": [r"geschichte", r"histor", r"jüdisch", r"kolonial"],
}

SCHEMA_CATEGORY = {
    "musicevent": "musik", "theaterevent": "buehne", "comedyevent": "comedy",
    "danceevent": "buehne", "literaryevent": "vortrag", "educationevent": "vortrag",
}

_compiled = {tag: re.compile("|".join(words), re.I) for tag, words in TAGS.items()}


_compiled_art = {tag: re.compile("|".join(words), re.I) for tag, words in ART_TAGS.items()}


def art_tags_for(text: str) -> list[str]:
    return [tag for tag, rx in _compiled_art.items() if rx.search(text or "")]


def tags_for(text: str) -> list[str]:
    return [tag for tag, rx in _compiled.items() if rx.search(text or "")]


def categorize(event: dict, venue: dict) -> tuple[str, list[str]]:
    text = " ".join(filter(None, [event.get("title"), event.get("subtitle"), event.get("description")]))
    if event.get("_category") == "ausstellung":
        return "ausstellung", art_tags_for(text) or list(venue.get("default_tags") or [])
    tags = tags_for(text)
    venue_cats = venue.get("categories") or ["musik"]
    schema = event.get("schema_type")
    if schema in SCHEMA_CATEGORY and SCHEMA_CATEGORY[schema] in venue_cats + ["musik", "buehne", "vortrag"]:
        return SCHEMA_CATEGORY[schema], tags
    tagset = set(tags)
    # Eindeutige Hinweise im Titel gelten auch an Orten, die sonst nur Musik machen
    title_tags = set(tags_for(event.get("title") or ""))
    if title_tags & {"lesung", "vortrag", "diskussion"}:
        return "vortrag", tags
    if title_tags & {"comedy", "kabarett"}:
        return "comedy", tags
    # Stärkste Hinweise aus dem Text, aber nur wenn die Spielstätte das anbietet
    # (oder der Hinweis sehr eindeutig ist).
    if "sport" in tagset and ("sport" in venue_cats or set(tags_for(event.get("title") or "")) & {"sport"}):
        return "sport", tags
    for cat in ("vortrag", "comedy", "buehne", "party"):
        if tagset & CATEGORY_FROM_TAGS[cat] and cat in venue_cats:
            return cat, tags
    if len(venue_cats) == 1:
        return venue_cats[0], tags
    if tagset & {"lesung", "vortrag", "diskussion"}:
        return "vortrag", tags
    return venue_cats[0], tags

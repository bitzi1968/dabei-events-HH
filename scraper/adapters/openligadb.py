"""Heimspiele Hamburger Fußballclubs über die kostenlose OpenLigaDB (api.openligadb.de)."""
from __future__ import annotations

from datetime import datetime

from dates import TZ, parse_iso, to_iso

LEAGUES = ["bl1", "bl2", "bl3"]
TICKETS = {"Hamburger SV": "https://www.hsv.de/tickets", "St. Pauli": "https://www.fcstpauli.com/tickets"}


def _season(now: datetime) -> int:
    return now.year if now.month >= 7 else now.year - 1


def scrape(venue: dict, fetch) -> list[dict]:
    import json
    team = venue["team"]
    now = datetime.now(TZ)
    out = []
    for league in LEAGUES:
        for season in {_season(now), _season(now) + (1 if now.month >= 5 and now.month < 7 else 0)}:
            try:
                data = json.loads(fetch.get(f"https://api.openligadb.de/getmatchdata/{league}/{season}"))
            except Exception:  # noqa: BLE001
                continue
            for m in data or []:
                home = (m.get("team1") or {}).get("teamName", "")
                away = (m.get("team2") or {}).get("teamName", "")
                if team.lower() not in home.lower() or m.get("matchIsFinished"):
                    continue
                start = parse_iso(m.get("matchDateTime") or "")
                if not start:
                    continue
                out.append({
                    "title": f"{home} – {away}",
                    "start": to_iso(start),
                    "url": TICKETS.get(team, venue["url"]),
                    "ticket_url": TICKETS.get(team),
                    "description": f"{(m.get('leagueName') or '').strip()} · {(m.get('group') or {}).get('groupName', '')}".strip(" ·"),
                })
    return out

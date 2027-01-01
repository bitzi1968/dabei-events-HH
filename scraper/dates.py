"""Datums-Erkennung für deutsche Programmseiten."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil import parser as dtparser

TZ = ZoneInfo("Europe/Berlin")

MONTHS = {
    "jan": 1, "januar": 1, "january": 1, "jän": 1,
    "feb": 2, "februar": 2, "february": 2,
    "mär": 3, "mrz": 3, "märz": 3, "maerz": 3, "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "mai": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6,
    "jul": 7, "juli": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oct": 10, "oktober": 10, "october": 10,
    "nov": 11, "november": 11,
    "dez": 12, "dec": 12, "dezember": 12, "december": 12,
}

_month_re = "|".join(sorted(MONTHS, key=len, reverse=True))
RE_NUMERIC = re.compile(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4})(?!\d)|(\d{2})(?![\d:.]))?")
RE_WORDY = re.compile(r"(?<!\d)(\d{1,2})\.?\s+(" + _month_re + r")\.?(?:\s+(\d{4}))?", re.I)
RE_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])")
RE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
RE_TIME = re.compile(r"(?<![\d.])([01]?\d|2[0-3])(?::([0-5]\d)(?!\d)|\.([0-5]\d)\s*(?:uhr|h)\b)", re.I)
RE_TIME_UHR = re.compile(r"(?<!\d)([01]?\d|2[0-3])\s*uhr", re.I)


def today() -> date:
    return datetime.now(TZ).date()


def _infer_year(month: int, day: int, ref: date | None = None) -> int:
    """Ohne Jahresangabe: nächstes Vorkommen (bis 2 Monate rückwirkend)."""
    ref = ref or today()
    year = ref.year
    try:
        candidate = date(year, month, day)
    except ValueError:
        return year
    if candidate < ref - timedelta(days=60):
        year += 1
    return year


def parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = dtparser.isoparse(value.strip())
    except (ValueError, OverflowError):
        try:
            dt = dtparser.parse(value.strip())
        except (ValueError, OverflowError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def parse_german(text: str, ref: date | None = None) -> datetime | None:
    """Erkennt z. B. 'Fr 19.12.2026 20:00', '19. Dezember', '19.12. | 20 Uhr'."""
    if not text:
        return None
    text = " ".join(text.split())
    d = None
    m = RE_ISO.search(text)
    if m:
        d = date(int(m[1]), int(m[2]), int(m[3]))
    if d is None:
        m = RE_NUMERIC.search(text)
        if m:
            day, month = int(m[1]), int(m[2])
            if 1 <= month <= 12 and 1 <= day <= 31:
                year = m[3] or m[4]
                if year:
                    year = int(year) + (2000 if len(year) == 2 else 0)
                else:
                    year = _infer_year(month, day, ref)
                try:
                    d = date(year, month, day)
                except ValueError:
                    d = None
    if d is None:
        m = RE_WORDY.search(text)
        if m:
            day, month = int(m[1]), MONTHS[m[2].lower().rstrip(".")]
            year = int(m[3]) if m[3] else _infer_year(month, day, ref)
            try:
                d = date(year, month, day)
            except ValueError:
                d = None
    if d is None:
        m = RE_SLASH.search(text)
        if m:
            day, month = int(m[1]), int(m[2])
            if 1 <= month <= 12 and 1 <= day <= 31:
                year = int(m[3]) + (2000 if m[3] and len(m[3]) == 2 else 0) if m[3] else _infer_year(month, day, ref)
                try:
                    d = date(year, month, day)
                except ValueError:
                    d = None
    if d is None:
        return None
    hour, minute = 0, 0
    rest = text
    if m:
        rest = text[m.end():] + " " + text[: m.start()]
    t = RE_TIME.search(rest) or RE_TIME_UHR.search(rest)
    if t:
        hour = int(t[1])
        minute = int(next((g for g in t.groups()[1:] if g), 0))
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=TZ)


def to_iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="minutes") if dt else None


def parse_range(text: str) -> tuple[datetime | None, datetime | None]:
    """Laufzeit wie '02.09.2026 – 14.03.2027', '21. Februar – 6. Juni 2027', 'ab 4.2.2026' oder 'bis 27. Juni 2027'.

    Das Ende zählt bis 23:59 mit. Was die Quelle nicht nennt, ist None.
    """
    def last_minute(d: datetime | None) -> datetime | None:
        return d.replace(hour=23, minute=59) if d else None

    text = " ".join((text or "").split())
    if re.match(r"(?:ab|seit)\b", text, re.I):
        return parse_german(text), None
    if re.match(r"bis\b", text, re.I):
        return None, last_minute(parse_german(text))
    parts = re.split(r"\s*(?:[–—-]|\bbis\b)\s*", text)
    if len(parts) != 2:
        return None, None
    start, end = parse_german(parts[0]), parse_german(parts[1])
    if not start or not end:
        return None, None
    if not re.search(r"\d{4}|\.\d{2}$", parts[0]):  # Jahr steht nur beim Ende
        start = start.replace(year=end.year)
        if start > end:
            start = start.replace(year=end.year - 1)
    return start, last_minute(end)

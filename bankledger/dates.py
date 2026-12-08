"""Dates as banks print them. The format is chosen once per layout from the dates actually on the statement."""
from __future__ import annotations

import re
from datetime import date, datetime

# Day-first formats come first: when a set of dates reads both ways, day first wins (Indian statements).
FORMATS = [
    ("%d/%m/%Y", "31/10/2026"),
    ("%d-%m-%Y", "31-10-2026"),
    ("%d.%m.%Y", "31.10.2026"),
    ("%d/%m/%y", "31/10/26"),
    ("%d-%m-%y", "31-10-26"),
    ("%d.%m.%y", "31.10.26"),
    ("%d-%b-%Y", "31-Oct-2026"),
    ("%d %b %Y", "31 Oct 2026"),
    ("%d-%b-%y", "31-Oct-26"),
    ("%d %b %y", "31 Oct 26"),
    ("%d/%b/%Y", "31/Oct/2026"),
    ("%d %B %Y", "31 October 2026"),
    ("%Y-%m-%d", "2026-10-31"),
    ("%m/%d/%Y", "10/31/2026"),
]
FORMAT_EXAMPLES = dict(FORMATS)


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = re.sub(r"\s*([/.-])\s*", r"\1", t)
    # "Sept" is common and strptime does not know it
    return re.sub(r"\bSept\b", "Sep", t, flags=re.I)


def parse_date(text: str, fmt: str) -> date | None:
    t = _clean(text)
    if not t:
        return None
    try:
        return datetime.strptime(t, fmt).date()
    except ValueError:
        return None


def guess_format(samples: list[str]) -> tuple[str | None, int]:
    """The format that reads the most of these texts, and how many it reads."""
    samples = [s for s in samples if s and s.strip()]
    best, best_n = None, 0
    for fmt, _ in FORMATS:
        n = sum(1 for s in samples if parse_date(s, fmt))
        if n > best_n:
            best, best_n = fmt, n
    return best, best_n


def looks_like_date(text: str) -> bool:
    return any(parse_date(text, f) for f, _ in FORMATS)

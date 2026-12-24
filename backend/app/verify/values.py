"""Small helpers every check uses: read a value by path, turn it into a number or a date, print money.

Extraction data is nested JSON shaped like the schema, and field paths point into it:

    data = {"total": 2952.0, "line_items": [{"amount": 1200.0}, {"amount": 1200.0}]}
    get_path(data, "total")                 -> 2952.0
    get_path(data, "line_items[1].amount")  -> 1200.0
    get_path(data, "tax")                   -> None   (missing is None, never an exception)

Values can arrive as numbers or as text ("2,400.00", "2026-11-14"), so the checks convert them
here, in one place, and treat anything they cannot read as missing.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.domain.extraction import ExtractionResult

_PATH_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
_NUMBER = re.compile(r"-?\d[\d,.]*\d|-?\d")


def get_path(data: Any, path: str) -> Any:
    """Walk "a.b[2].c" through dicts and lists; None as soon as a step is missing."""
    current = data
    for key, index in _PATH_PART.findall(path):
        if key:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                return None
            current = current[int(index)]
    return current


def is_missing(value: Any) -> bool:
    """None, empty text and empty lists all count as 'not there'."""
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def parse_number(raw: str) -> float | None:
    """One number as written: "2,400.00" -> 2400.0 (adapted from Continuity's verify.py).

    OCR often reads a comma as a dot ("2.100.00"). With two or more separators and 2 digits after
    the last one, the last is the decimal point and the others are thousands separators.
    """
    sign = -1.0 if raw.startswith("-") else 1.0
    raw = raw.lstrip("-")
    parts = re.split(r"[.,]", raw)
    if len(parts) > 2 and len(parts[-1]) == 2 and all(len(p) == 3 for p in parts[1:-1]):
        return sign * float("".join(parts[:-1]) + "." + parts[-1])
    try:
        return sign * float(raw.replace(",", ""))
    except ValueError:  # "1.2.3": not a number we can trust
        return None


def numbers_in(text: str) -> list[float]:
    """All numbers in a text: "$2,400.00 after 2 hrs" -> [2400.0, 2.0]."""
    return [n for n in (parse_number(m) for m in _NUMBER.findall(text)) if n is not None]


def to_number(value: Any) -> float | None:
    """A float from a number or from text like "$2,400.00"; None when it is not one number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        found = numbers_in(value)
        return found[0] if len(found) == 1 else None
    return None


def to_date(value: Any) -> date | None:
    """A date from a date or an ISO string ("2026-11-14"); None otherwise."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def money(value: float) -> str:
    """2952.0 -> "2,952.00", the way people read amounts."""
    return f"{value:,.2f}"


def nice_date(value: date) -> str:
    """2026-11-14 -> "14 Nov 2026" (no ambiguity between US and EU day order)."""
    return value.strftime("%d %b %Y").lstrip("0")


def label(path: str) -> str:
    """ "unit_price" -> "unit price", for messages people read."""
    return path.replace("_", " ")


def page_of(extraction: ExtractionResult, path: str) -> int | None:
    """The page a value was read from, when it has evidence."""
    found = extraction.get(path)
    return found.evidence.page if found and found.evidence else None


def read_from(extraction: ExtractionResult, path: str) -> str:
    """ "read from page 1" when we know the page, so a reviewer knows where to look."""
    page = page_of(extraction, path)
    return f"read from page {page}" if page else "extracted"

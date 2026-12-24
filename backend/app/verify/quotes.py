"""Does a quote prove a value? (adapted from Continuity's app/extraction/verify.py)

Two separate questions, both needed before we trust a value:

    1. is the quote really on that page?      quote_on_page("Total: $2,952.00", page_text)
    2. does the quote hold the value?         quote_supports("money", 2952.0, "Total: $2,952.00")

    field total = 2952.0, quote "Total: $2,952.00"
        numbers in the quote: [2952.0] ──▶ 2952.0 is there ──▶ supported
    field total = 2592.0, quote "Total: $2,952.00"
        numbers in the quote: [2952.0] ──▶ 2592.0 is not there ──▶ NOT supported

The first stops a model from inventing a line; the second stops it from pairing a real line with an
invented number.

How each field type is checked:
    money / number / integer  a number in the quote equals the value ($, commas and ".00" don't matter)
    date                      the date appears in the quote in any common format (12/14/2026, Dec 14, 2026...)
    boolean                   true needs a supporting word ("yes", "signed", "x"...), false needs nothing
    text / enum               most of the value's words are in the quote (ids and numbers: exactly)
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.verify.values import numbers_in, to_date, to_number

TEXT_OVERLAP = 0.6  # share of the value's words that must be in the quote
BOOL_WORDS = ("yes", "true", "signed", "✓", "x")
NEGATIONS = ("unsigned", "not ", "false")


def normalise(text: str) -> str:
    """Lower case, one space between words: OCR line breaks and double spaces must not matter."""
    return re.sub(r"\s+", " ", text).strip().lower()


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def quote_on_page(quote: str, page_text: str) -> bool:
    """True when the quote's words appear, in order, on the page (spacing and case ignored).

    A quote may span two lines, so the page's lines are joined with spaces before comparing.
    """
    q = normalise(quote)
    return bool(q) and q in normalise(page_text)


def date_spellings(d: date) -> list[str]:
    """Ways a date is commonly written, all lower case."""
    out: set[str] = set()
    formats = (
        "%m/%d/%Y",
        "%m/%d/%y",
        "%d/%m/%Y",
        "%Y-%m-%d",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%d-%b-%Y",
        "%m-%d-%Y",
        "%d.%m.%Y",
        "%m.%d.%Y",
        "%b %d %Y",
        "%Y/%m/%d",
    )
    for fmt in formats:
        s = d.strftime(fmt).lower()
        out.add(s)
        out.add(re.sub(r"(?<!\d)0(\d)", r"\1", s))  # 12/04/2026 -> 12/4/2026, dec 04 -> dec 4
    return sorted(out)


def _number_supported(value: Any, quote: str) -> bool:
    v = to_number(value)
    return v is not None and any(abs(n - v) < 0.005 for n in numbers_in(quote))


def _date_supported(value: Any, quote: str) -> bool:
    d = to_date(value)
    if d is None:
        return False
    q = normalise(quote)
    return any(s in q for s in date_spellings(d))


def _bool_supported(value: Any, quote: str) -> bool:
    if not value:
        return True  # "no" is the safe default; nothing to prove
    q = normalise(quote) + " "
    if any(n in q for n in NEGATIONS):
        return False
    return any(re.search(r"(?<![a-z])" + re.escape(w), q) for w in BOOL_WORDS)


def _text_supported(value: Any, quote: str, name: str) -> bool:
    v = str(value)
    if name.endswith(("_id", "_number", "_no")):  # "INV-1042" == "inv 1042"
        return bool(_alnum(v)) and _alnum(v) in _alnum(quote)
    if name.endswith("phone"):
        digits = re.sub(r"\D", "", v)
        return bool(digits) and digits in re.sub(r"\D", "", quote)
    words = [w for w in re.findall(r"[a-z0-9]+", v.lower()) if len(w) > 1 or w.isdigit()]
    if not words:
        return True
    quote_words = set(re.findall(r"[a-z0-9]+", quote.lower()))
    joined = _alnum(quote)  # OCR sometimes eats spaces: "DallasTX"
    hits = sum(w in quote_words or w in joined for w in words)
    return hits / len(words) >= TEXT_OVERLAP


def quote_supports(field_type: str, value: Any, quote: str, name: str = "") -> bool:
    """Is `value` written in `quote`? field_type is a FieldSpec.type ("money", "date", "text", ...)."""
    if value is None:
        return True  # nothing claimed, nothing to prove
    if not quote.strip():
        return False
    if field_type in ("money", "number", "integer"):
        return _number_supported(value, quote)
    if field_type == "date":
        return _date_supported(value, quote)
    if field_type == "boolean":
        return _bool_supported(value, quote)
    return _text_supported(value, quote, name)

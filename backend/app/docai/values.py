"""Typed values: read a value of a FieldType out of text, and check that a quote really holds it.

    parse("money", "Total due (USD) $1,690.20")   ─▶ 1690.2
    parse("date",  "Issued 02 Dec 2026")           ─▶ "2026-12-02"   (always an ISO string)
    supports("money", 1690.2, "Total $1,690.20")   ─▶ ok
    supports("money", 1600.0, "Total $1,690.20")   ─▶ "1600 does not appear in the quote"

Extraction and verification share these functions, so "what the extractor read" and "what the
checker accepts" can never drift apart. Adapted from Continuity's extract.py + verify.py, with
the freight-only parsers (times, lumper terms) removed and dates widened to many formats.

Conventions a reader of the code should know:
- numeric dates like 03/04/2026 are read month-first (US) unless the first part is > 12;
  dotted dates (03.04.2026) are read day-first, as in Europe.
- fields named *_rate or *_percent take a percentage ("8%" ─▶ 8.0), and need a "%" in the text.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

from app.domain.schema import FieldSpec, FieldType

NONE_WORDS = {"", "-", "--", "n/a", "na", "none", "nil", "null", "not applicable"}
TEXT_OVERLAP = 0.6  # share of a text value's words that must appear in its quote

# ---------- normalising text ----------

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
_QUOTES = dict.fromkeys(map(ord, "‘’‚‛"), "'") | dict.fromkeys(map(ord, "“”"), '"')


def norm(s: str) -> str:
    """Lower case, one kind of dash and quote, single spaces: how quotes are compared."""
    s = unicodedata.normalize("NFKC", s).translate(_DASHES).translate(_QUOTES)
    return re.sub(r"\s+", " ", s).strip().lower()


def label_pattern(label: str) -> str:
    """A printed label as a regex: any spacing between its words, and it must end at a word edge."""
    words = [re.escape(w.strip(".")) + r"\.?" for w in norm(label).replace(":", " ").split() if w.strip(".")]
    if not words:
        return r"(?!)"
    edge = r"(?![a-z0-9])" if label.rstrip(" .:")[-1:].isalnum() else ""  # "p.o. #PO-1" has no edge after "#"
    return r"\s*".join(words) + edge


def humanize(name: str) -> str:
    return name.replace("_", " ")


def percent_field(spec: FieldSpec) -> bool:
    return spec.type == "number" and spec.name.endswith(("_rate", "_percent", "_pct"))


# ---------- numbers ----------

_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,.]*\d(?![\w])|(?<![\w.])-?\d(?![\w])|(?<![\w\d])\.\d+")
_CURRENCY = re.compile(r"[$€£¥₹]|\b(?:usd|eur|gbp|inr|aud|cad|chf|jpy|sgd|nzd)\b", re.I)


def parse_number(raw: str) -> float | None:
    """One number as written: "2,400.00" → 2400.0; "1.234,56" (European) → 1234.56.

    OCR often reads a comma as a dot ("2.100.00"): with two or more separators and 2 digits after
    the last one, the last is the decimal point and the others are thousands separators.
    """
    neg = raw.startswith("-")
    raw = raw.lstrip("-")
    parts = re.split(r"[.,]", raw)
    if len(parts) > 2 and len(parts[-1]) in (1, 2) and all(len(p) == 3 for p in parts[1:-1]):
        value = float("".join(parts[:-1]) + "." + parts[-1])
    elif len(parts) == 2 and "," in raw and len(parts[1]) in (1, 2):
        value = float(parts[0] + "." + parts[1])  # "125,50": a decimal comma
    else:
        try:
            value = float(raw.replace(",", ""))
        except ValueError:  # "1.2.3": not a number we can trust
            return None
    return -value if neg else value


def _number_tokens(text: str) -> list[tuple[float, bool, bool]]:
    """(value, is_percent, looks_like_money) for each number that is not part of a date or an id."""
    out = []
    for m in _NUMBER.finditer(text):
        before, after = text[: m.start()], text[m.end() :]
        if re.match(r"\s*[/]\d", after) or re.search(r"\d[/]\s*$", before):
            continue  # part of 12/02/2026
        if re.match(r"-\d", after) or re.search(r"\d-$", before):
            continue  # part of 2026-12-02 or an id like 55-0192
        value = parse_number(m.group())
        if value is None:
            continue
        percent = bool(re.match(r"\s*%", after))
        money = bool(re.search(r"\.\d{2}$|,\d{2}$", m.group())) or bool(_CURRENCY.search(before[-6:]))
        out.append((value, percent, money))
    return out


def numbers_in(text: str) -> list[float]:
    """Every number in a text, ids and dates included: "$2,400.00 after 2 hrs" → [2400.0, 2.0]."""
    return [v for v in (parse_number(m.group()) for m in _NUMBER.finditer(_unglue(text))) if v is not None]


def _unglue(text: str) -> str:
    """OCR often drops the space in "EUR1500.23"; put it back so the number stands alone."""
    return re.sub(r"(?<![A-Za-z])([A-Z]{3})(?=\d)", r"\1 ", text)


def to_money(text: str) -> float | None:
    """The amount in a text: a number with a currency sign or 2 decimals first, else the first number."""
    text = _unglue(text)
    tokens = [t for t in _number_tokens(text) if not t[1]]
    money = [t for t in tokens if t[2]]
    pick = money[0] if money else (tokens[0] if tokens else None)
    return round(pick[0], 2) if pick else None


def to_number(text: str, percent: bool = False) -> float | None:
    tokens = _number_tokens(text)
    if percent:
        tokens = [t for t in tokens if t[1]]
    return tokens[0][0] if tokens else None


def to_integer(text: str) -> int | None:
    value = to_number(text)
    return int(value) if value is not None and float(value).is_integer() else None


# ---------- dates ----------

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun",
                                       "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}  # fmt: skip
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE_PATTERNS = [
    ("ymd", re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")),
    (
        "dmy_text",
        re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/]+{_MON}[\s,\-/]+(\d{{4}}|\d{{2}})(?!\d)", re.I),
    ),
    ("mdy_text", re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\d)", re.I)),
    ("numeric", re.compile(r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\d/])")),
]


def _make_date(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    try:
        return date(y, m, d)
    except ValueError:
        return None


def dates_in(text: str) -> list[tuple[int, date]]:
    """Every date in a text with its position, in any common format."""
    found: list[tuple[int, date]] = []
    for kind, pattern in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groups()
            if kind == "ymd":
                d = _make_date(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "dmy_text":
                d = _make_date(int(g[2]), _MONTHS[g[1].lower()[:3]], int(g[0]))
            elif kind == "mdy_text":
                d = _make_date(int(g[2]), _MONTHS[g[0].lower()[:3]], int(g[1]))
            else:
                a, sep, b, y = int(g[0]), g[1], int(g[2]), int(g[3])
                day_first = sep == "." or a > 12
                d = _make_date(y, b, a) if day_first else _make_date(y, a, b)
            if d is not None and not any(abs(pos - m.start()) < 3 for pos, _ in found):
                found.append((m.start(), d))
    return sorted(found)


def to_date(text: str) -> str | None:
    found = dates_in(text)
    return found[0][1].isoformat() if found else None


# ---------- booleans, enums, text ----------

_TRUE = {"yes", "y", "true", "x", "[x]", "checked", "✓", "✔", "☑", "1"}
_FALSE = {"no", "n", "false", "[ ]", "unchecked", "☐", "0"}


def to_boolean(text: str) -> bool | None:
    t = norm(text).strip(" :.")
    if t in _TRUE or t.split(" ")[0] in _TRUE:
        return True
    if t in _FALSE or t.split(" ")[0] in _FALSE:
        return False
    return None


def to_enum(text: str, values: list[str]) -> str | None:
    t = norm(text)
    for v in sorted(values, key=len, reverse=True):  # longest first: "partially paid" before "paid"
        if re.search(rf"(?<![a-z0-9]){label_pattern(v)}", t):
            return v
    return None


def to_text(text: str) -> str | None:
    t = re.split(r"\s{2,}", text.strip(" \t:#-|.,;"), maxsplit=1)[0].strip()  # a column gap ends the value
    return None if t.lower() in NONE_WORDS else t


def parse(spec: FieldSpec, text: str) -> Any:
    """The value of `spec`'s type in `text`, JSON-safe, or None if the text holds none."""
    kind: FieldType = spec.type
    if kind == "money":
        return to_money(text)
    if kind == "number":
        return to_number(text, percent=percent_field(spec))
    if kind == "integer":
        return to_integer(text)
    if kind == "date":
        return to_date(text)
    if kind == "boolean":
        return to_boolean(text)
    if kind == "enum":
        return to_enum(text, spec.enum_values)
    if kind == "text":
        return to_text(text)
    return None


def coerce(spec: FieldSpec, raw: Any) -> Any:
    """A value proposed by a model (any JSON) as this field's type, or None."""
    if raw is None:
        return None
    if spec.type in ("money", "number") and isinstance(raw, int | float) and not isinstance(raw, bool):
        return round(float(raw), 2) if spec.type == "money" else float(raw)
    if spec.type == "integer" and isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if spec.type == "boolean" and isinstance(raw, bool):
        return raw
    if spec.type == "number" and percent_field(spec):
        return to_number(str(raw))  # the model may drop the "%" sign
    return parse(spec, str(raw))


# ---------- does the quote hold the value? ----------


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", norm(s))


def supports(spec: FieldSpec, value: Any, quote: str) -> str | None:
    """None if `quote` holds `value`, else the reason it does not (a model can't pair a real line with
    an invented number)."""
    if value is None:
        return None
    if not quote.strip():
        return "no quote"
    kind = spec.type
    if kind in ("money", "number", "integer"):
        if any(abs(n - float(value)) < 0.005 for n in numbers_in(quote)):
            return None
        return f"{float(value):g} does not appear in the quote"
    if kind == "date":
        if any(d.isoformat() == value for _, d in dates_in(quote)):
            return None
        return f"{value} does not appear in the quote"
    if kind == "boolean":
        marks = _TRUE if value else _FALSE
        words = set(re.findall(r"\[[x ]\]|[^\s:;,.]+", norm(quote)))
        return None if words & marks else f"no {'yes' if value else 'no'} mark in the quote"
    if kind == "enum":
        return None if to_enum(quote, [str(value)]) else f"{value!r} is not in the quote"
    text = str(value)
    if " " not in text.strip() and re.search(r"\d", text):  # ids, numbers, phone numbers: exact
        return None if _alnum(text) in _alnum(quote) else f"{text} is not in the quote"
    words = re.findall(r"[a-z0-9]+", norm(text))
    if not words:
        return None
    quote_words, joined = set(re.findall(r"[a-z0-9]+", norm(quote))), _alnum(quote)
    hits = sum(w in quote_words or w in joined for w in words)  # OCR sometimes eats spaces
    if hits / len(words) >= TEXT_OVERLAP:
        return None
    return f"only {hits}/{len(words)} words of {text!r} are in the quote"

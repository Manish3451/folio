"""The organisation's own rules. Generic on purpose: every check takes the field name as a parameter,
so an admin can point it at any document type from the rules editor.

    duplicate        same vendor + invoice number seen before (ctx.find_duplicate asks the database)
    not_future       a date is not after today (a typo like 2062 instead of 2026)
    date_order       one date is not before another (due >= issue, period end >= period start)
    approved_vendor  a name is on the org's approved list (fuzzy: "Alder Freight Inc." = "ALDER FREIGHT")
    in_range         a number is between min and max (total.limit)
    pattern          a text matches a regular expression (e.g. ^INV-\\d{4}$)
    field_equals     a field has one exact value (e.g. currency = "USD")
"""

from __future__ import annotations

import re
from datetime import timedelta
from difflib import SequenceMatcher
from typing import Any

from app.verify.registry import CheckInput, Outcome, field_param, fields_param, number_param, register
from app.verify.values import get_path, is_missing, label, money, nice_date, read_from, to_date, to_number

COMPANY_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "llp", "co", "corp", "corporation", "plc", "gmbh"}
NAME_SIMILARITY = 0.9  # how close two vendor names must be after normalising (typos, OCR slips)


def _value(c: CheckInput, path: str) -> Any:
    return get_path(c.extraction.data, path)


@register(
    "duplicate",
    kind="business",
    reason="duplicate",
    title="Not a duplicate",
    description="No earlier document has the same values in these fields (e.g. vendor + invoice number).",
    params={"fields": fields_param("Fields that together identify a document.", ["vendor_name", "invoice_number"])},
)
def duplicate(c: CheckInput) -> list[Outcome]:
    keys: list[str] = c.params.get("fields", ["vendor_name", "invoice_number"])
    missing = [label(k) for k in keys if is_missing(_value(c, k))]
    if missing:
        return [Outcome("warn", f"Could not check for duplicates: {', '.join(missing)} not read.")]
    earlier = c.ctx.find_duplicate(c.extraction.data)
    shown = " + ".join(str(_value(c, k)) for k in keys)
    if earlier:
        return [Outcome("fail", f"{shown} was already received as document {earlier}.", list(keys))]
    return [Outcome("pass", f"{shown} has not been seen before.", list(keys))]


@register(
    "not_future",
    kind="business",
    reason="business rule",
    title="Date is not in the future",
    description="A date is not later than today (plus a few grace days).",
    params={
        "field": field_param("The date field.", "issue_date"),
        "grace_days": number_param("Grace days", "Days after today still accepted.", 0, 0),
    },
    required=["field"],
)
def not_future(c: CheckInput) -> list[Outcome]:
    path = c.params.get("field", "issue_date")
    value = to_date(_value(c, path))
    if value is None:
        return [Outcome("warn", f"Could not check: {label(path)} not read.")]
    latest = c.ctx.today + timedelta(days=int(c.params.get("grace_days", 0)))
    if value > latest:
        days = (value - c.ctx.today).days
        return [Outcome("fail", f"The {label(path)} {nice_date(value)} is {days} days in the future.", [path])]
    return [Outcome("pass", f"The {label(path)} {nice_date(value)} is not in the future.", [path])]


@register(
    "date_order",
    kind="business",
    reason="business rule",
    title="Dates in order",
    description="The later date is on or after the earlier one (e.g. due date >= issue date).",
    params={
        "earlier": field_param("The date that comes first.", "issue_date"),
        "later": field_param("The date that must not be before it.", "due_date"),
    },
    required=["earlier", "later"],
)
def date_order(c: CheckInput) -> list[Outcome]:
    first_path, second_path = c.params.get("earlier", "issue_date"), c.params.get("later", "due_date")
    first, second = to_date(_value(c, first_path)), to_date(_value(c, second_path))
    if first is None or second is None:
        missing = [label(p) for p, v in ((first_path, first), (second_path, second)) if v is None]
        return [Outcome("warn", f"Could not check: {', '.join(missing)} not read.")]
    if second < first:
        return [
            Outcome(
                "fail",
                f"The {label(second_path)} {nice_date(second)} is before the {label(first_path)} {nice_date(first)}.",
                [second_path],
            )
        ]
    return [
        Outcome(
            "pass",
            f"The {label(second_path)} {nice_date(second)} is on or after {nice_date(first)}.",
            [first_path, second_path],
        )
    ]


def normalise_company(name: str) -> str:
    """ "Alder Freight, Inc." -> "alder freight": case, punctuation and legal suffixes don't matter."""
    words = re.findall(r"[a-z0-9&]+", name.lower())
    return " ".join(w for w in words if w not in COMPANY_SUFFIXES)


def same_company(a: str, b: str) -> bool:
    x, y = normalise_company(a), normalise_company(b)
    return bool(x) and (x == y or SequenceMatcher(None, x, y).ratio() >= NAME_SIMILARITY)


@register(
    "approved_vendor",
    kind="business",
    reason="business rule",
    title="Vendor on the approved list",
    description="The vendor name matches one on the org's approved list (case, punctuation and Inc/Ltd ignored).",
    params={
        "vendors": {"type": "array", "items": {"type": "string"}, "title": "Approved vendors", "default": []},
        "field": field_param("The field with the vendor name.", "vendor_name"),
    },
    required=["vendors"],
    doc_types=["invoice"],
)
def approved_vendor(c: CheckInput) -> list[Outcome]:
    path = c.params.get("field", "vendor_name")
    vendors: list[str] = c.params.get("vendors", [])
    name = _value(c, path)
    if not vendors:
        return [Outcome("warn", "Could not check: the approved vendor list is empty.")]
    if is_missing(name):
        return [Outcome("warn", f"Could not check: {label(path)} not read.")]
    match = next((v for v in vendors if same_company(str(name), v)), None)
    if match:
        return [Outcome("pass", f"{name} is on the approved list (as {match}).", [path])]
    return [Outcome("fail", f"{name} is not on the approved list of {len(vendors)} vendors.", [path])]


@register(
    "in_range",
    kind="business",
    reason="business rule",
    title="Number within limits",
    description="A number is at least `min` and at most `max` (either may be left out), e.g. total <= 10,000.",
    params={
        "field": field_param("The number field.", "total"),
        "min": number_param("Minimum", "Smallest allowed value."),
        "max": number_param("Maximum", "Largest allowed value."),
    },
    required=["field"],
)
def in_range(c: CheckInput) -> list[Outcome]:
    path = c.params.get("field", "total")
    low, high = c.params.get("min"), c.params.get("max")
    value = to_number(_value(c, path))
    if value is None:
        return [Outcome("warn", f"Could not check: {label(path)} not read.")]
    where = read_from(c.extraction, path)
    if high is not None and value > float(high):
        return [Outcome("fail", f"The {label(path)} {where} is {money(value)}, above the limit {money(high)}.", [path])]
    if low is not None and value < float(low):
        return [
            Outcome("fail", f"The {label(path)} {where} is {money(value)}, below the minimum {money(low)}.", [path])
        ]
    return [Outcome("pass", f"The {label(path)} {money(value)} is within limits.", [path])]


@register(
    "pattern",
    kind="business",
    reason="business rule",
    title="Text matches a pattern",
    description="A text field matches a regular expression, e.g. ^INV-\\d{4,}$ for invoice numbers.",
    params={
        "field": field_param("The text field."),
        "pattern": {"type": "string", "title": "Pattern", "description": "Python regular expression (full match)."},
        "ignore_case": {"type": "boolean", "title": "Ignore case", "default": True},
    },
    required=["field", "pattern"],
)
def pattern(c: CheckInput) -> list[Outcome]:
    path, expr = c.params.get("field", ""), c.params.get("pattern", "")
    value = _value(c, path)
    if not path or not expr:
        return [Outcome("warn", "Could not check: the rule needs a field and a pattern.")]
    if is_missing(value):
        return [Outcome("warn", f"Could not check: {label(path)} not read.")]
    try:
        regex = re.compile(expr, re.IGNORECASE if c.params.get("ignore_case", True) else 0)
    except re.error as e:
        return [Outcome("warn", f"Could not check: the pattern {expr!r} is not valid ({e}).")]
    if regex.fullmatch(str(value).strip()):
        return [Outcome("pass", f"The {label(path)} {value} matches {expr}.", [path])]
    return [Outcome("fail", f"The {label(path)} {value} does not match {expr}.", [path])]


def _equal(a: Any, b: Any) -> bool:
    x, y = to_number(a), to_number(b)
    if x is not None and y is not None:
        return abs(x - y) < 0.005
    return str(a).strip().lower() == str(b).strip().lower()


@register(
    "field_equals",
    kind="business",
    reason="business rule",
    title="Field has a fixed value",
    description="A field equals one value (text ignores case), e.g. currency = USD.",
    params={
        "field": field_param("The field."),
        "value": {"type": ["string", "number", "boolean"], "title": "Value"},
    },
    required=["field", "value"],
)
def field_equals(c: CheckInput) -> list[Outcome]:
    path, wanted = c.params.get("field", ""), c.params.get("value")
    value = _value(c, path)
    if not path or wanted is None:
        return [Outcome("warn", "Could not check: the rule needs a field and a value.")]
    if is_missing(value):
        return [Outcome("warn", f"Could not check: {label(path)} not read.")]
    if _equal(value, wanted):
        return [Outcome("pass", f"The {label(path)} is {value}.", [path])]
    return [Outcome("fail", f"The {label(path)} is {value}, expected {wanted}.", [path], wanted)]

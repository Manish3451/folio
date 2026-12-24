"""No value without proof: every value's quote is on its page AND holds the value.

    field total = 2952.0, evidence page 1, quote "Total: $2,952.00"
        1. is "total: $2,952.00" in page 1's text?    yes
        2. does the quote contain 2952.0?               yes   ──▶ proven

Extraction already drops values that fail this (DA's extract), so this check is the independent
second look: it catches a value a person or a later step changed, or a quote from the wrong page.
Values a person typed in review (source "human") are trusted without a quote.
"""

from __future__ import annotations

import re

from app.domain.extraction import ExtractedField
from app.domain.schema import DocSchema
from app.verify.quotes import quote_on_page, quote_supports
from app.verify.registry import CheckInput, Outcome, register
from app.verify.values import is_missing

_INDEX = re.compile(r"\[\d+\]")


def field_type(schema: DocSchema, path: str) -> str:
    """Type of the field a path points to: "line_items[2].amount" -> the amount column's type."""
    parts = _INDEX.sub("", path).split(".")
    spec = schema.field(parts[0])
    for part in parts[1:]:
        spec = next((col for col in spec.columns if col.name == part), None) if spec else None
    return spec.type if spec else "text"


def _problem(c: CheckInput, f: ExtractedField) -> str | None:
    """Why this field's proof does not hold, or None when it does."""
    ev = f.evidence
    if ev is None or not ev.quote.strip():
        return "no quote"
    page = c.doc.page(ev.page)
    if page is None:
        return f"page {ev.page} does not exist"
    if not quote_on_page(ev.quote, page.text):
        return f'"{ev.quote}" is not on page {ev.page}'
    name = f.path.rsplit(".", 1)[-1]
    if not quote_supports(field_type(c.schema, f.path), f.value, ev.quote, name):
        return f'"{ev.quote}" does not hold the value {f.value}'
    return None


@register(
    "evidence_quote",
    kind="evidence",
    reason="evidence",
    title="Every value is proven by its quote",
    description="Each value's quote is found on its page and contains the value.",
)
def evidence_quote(c: CheckInput) -> list[Outcome]:
    checked = [f for f in c.extraction.fields if f.source != "human" and not is_missing(f.value)]
    if not checked:
        return [Outcome("warn", "No extracted values to check.")]
    problems = [(f.path, p) for f in checked if (p := _problem(c, f))]
    if not problems:
        paths = [f.path for f in checked]
        return [Outcome("pass", f"All {len(checked)} values are on their pages and hold their quotes.", paths)]
    shown = "; ".join(f"{path}: {why}" for path, why in problems[:3])
    more = f" (and {len(problems) - 3} more)" if len(problems) > 3 else ""
    return [
        Outcome(
            "fail", f"{len(problems)} of {len(checked)} values lack proof. {shown}{more}.", [p for p, _ in problems]
        )
    ]

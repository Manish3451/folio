"""Scoring helpers: compare what Folio extracted with the answer key, field by field.

Every field slot of every document lands in exactly one bucket:

    answer key has a value?   Folio filled it?   equal after normalising?   bucket
    yes                       yes                yes                         right
    yes                       yes                no                          wrong
    yes                       no                 -                           missed
    no                        yes                -                           extra   (made something up)
    no                        no                 -                           absent  (correctly left empty)

    field accuracy = right / (right + wrong + missed + extra)      absent slots are not counted
    recall         = (right + wrong) / (right + wrong + missed)    "filled when present"
    precision      = right / (right + wrong + extra)                "right when filled"

Normalising first means "1,234.5" and 1234.50 count as the same money, and "ACME  Ltd" equals "acme ltd".
Dates must be ISO (the schema says so); a date in another format is a real bug and counts as wrong.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.domain.schema import DocSchema, FieldSpec

BUCKETS = ("right", "wrong", "missed", "extra", "absent")
_MONEY_JUNK = re.compile(r"[^\d.\-]")


def is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def norm_money(value: Any) -> float | None:
    """1,234.50 / "USD 1,234.5" / 1234.5 -> 1234.5 (rounded to cents). None when it is not a number."""
    if isinstance(value, bool) or is_empty(value):
        return None
    if isinstance(value, int | float):
        return round(float(value), 2)
    text = _MONEY_JUNK.sub("", str(value))
    try:
        return round(float(text), 2)
    except ValueError:
        return None


def norm_number(value: Any) -> float | None:
    if isinstance(value, bool) or is_empty(value):
        return None
    try:
        return round(float(str(value).replace(",", "")), 4)
    except ValueError:
        return None


def norm_date(value: Any) -> str | None:
    """A date as YYYY-MM-DD. Only real dates and ISO strings count (the schema promises ISO)."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if is_empty(value):
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return None


def norm_text(value: Any) -> str | None:
    if is_empty(value):
        return None
    return " ".join(str(value).split()).casefold()


def normalise(value: Any, field_type: str) -> Any:
    if field_type == "money":
        return norm_money(value)
    if field_type in ("number", "integer"):
        return norm_number(value)
    if field_type == "date":
        return norm_date(value)
    return norm_text(value)


def bucket(predicted: Any, truth: Any, field_type: str) -> str:
    """Which of the five buckets one field slot falls in (see module docstring)."""
    has_truth, has_pred = not is_empty(truth), not is_empty(predicted)
    if has_truth and has_pred:
        same = normalise(predicted, field_type) == normalise(truth, field_type)
        return "right" if same and normalise(truth, field_type) is not None else "wrong"
    if has_truth:
        return "missed"
    return "extra" if has_pred else "absent"


@dataclass
class TableScore:
    """Line items compared cell by cell, row i of the answer key against row i of the extraction."""

    right: int = 0
    cells: int = 0
    rows_truth: int = 0
    rows_pred: int = 0

    @property
    def perfect(self) -> bool:
        return self.right == self.cells


def score_table(predicted: Any, truth: Any, columns: list[FieldSpec]) -> TableScore:
    pred_rows = predicted if isinstance(predicted, list) else []
    truth_rows = truth if isinstance(truth, list) else []
    score = TableScore(rows_truth=len(truth_rows), rows_pred=len(pred_rows))
    for i in range(max(len(pred_rows), len(truth_rows))):
        p = pred_rows[i] if i < len(pred_rows) and isinstance(pred_rows[i], dict) else {}
        t = truth_rows[i] if i < len(truth_rows) else {}
        for col in columns:
            score.cells += 1
            score.right += bucket(p.get(col.name), t.get(col.name), col.type) in ("right", "absent")
    return score


@dataclass
class DocScore:
    """One document against its answer key: a bucket per scalar field, plus the table score."""

    buckets: dict[str, str] = field(default_factory=dict)
    tables: dict[str, TableScore] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # readable "field: expected X, got Y" lines

    @property
    def exact(self) -> bool:
        return all(b in ("right", "absent") for b in self.buckets.values()) and all(
            t.perfect for t in self.tables.values()
        )


def score_document(predicted: dict[str, Any] | None, truth: dict[str, Any], schema: DocSchema) -> DocScore:
    """Compare extracted data (None = nothing was extracted) with the answer key, using the schema's types."""
    pred = predicted or {}
    out = DocScore()
    for spec in schema.fields:
        if spec.type == "table":
            table = score_table(pred.get(spec.name), truth.get(spec.name), spec.columns)
            out.tables[spec.name] = table
            if not table.perfect:
                out.problems.append(
                    f"{spec.name}: {table.right}/{table.cells} cells right "
                    f"({table.rows_pred} rows read, {table.rows_truth} expected)"
                )
            continue
        b = bucket(pred.get(spec.name), truth.get(spec.name), spec.type)
        out.buckets[spec.name] = b
        if b in ("wrong", "missed", "extra"):
            out.problems.append(f"{spec.name}: expected {truth.get(spec.name)!r}, got {pred.get(spec.name)!r} ({b})")
    return out


def rates(counts: Counter[str]) -> dict[str, float | None]:
    """field accuracy, precision and recall from bucket counts (None when there is nothing to divide)."""
    right, wrong, missed, extra = counts["right"], counts["wrong"], counts["missed"], counts["extra"]
    return {
        "accuracy": ratio(right, right + wrong + missed + extra),
        "precision": ratio(right, right + wrong + extra),
        "recall": ratio(right + wrong, right + wrong + missed),
    }


def ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def percentile(values: list[float], pct: float) -> float | None:
    """Linear-interpolated percentile (pct in 0..100), the same as numpy's default."""
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * pct / 100
    low, high = math.floor(pos), math.ceil(pos)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def hit_at_k(ranked: list[tuple[str, int, int]], gold_file: str, gold_page: int, k: int) -> bool:
    """Is the gold page inside one of the first k results? Each result is (file, page_from, page_to)."""
    return any(f == gold_file and lo <= gold_page <= hi for f, lo, hi in ranked[:k])

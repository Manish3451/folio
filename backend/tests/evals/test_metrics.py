"""Metric functions on hand-made cases: if these are wrong, every eval number is wrong."""

from __future__ import annotations

from collections import Counter
from datetime import date

import pytest

from app.domain.schema import DocSchema, FieldSpec
from app.evals.metrics import (
    bucket,
    hit_at_k,
    norm_date,
    norm_money,
    norm_text,
    percentile,
    rates,
    score_document,
    score_table,
)

COLUMNS = [FieldSpec(name="description"), FieldSpec(name="amount", type="money")]
SCHEMA = DocSchema(
    doc_type="invoice",
    title="Invoice",
    fields=[
        FieldSpec(name="invoice_number"),
        FieldSpec(name="total", type="money"),
        FieldSpec(name="issue_date", type="date"),
        FieldSpec(name="po_number"),
        FieldSpec(name="line_items", type="table", columns=COLUMNS),
    ],
)


@pytest.mark.parametrize(
    ("raw", "want"),
    [("1,234.50", 1234.5), ("USD 1,234.5", 1234.5), (1234.499, 1234.5), (12, 12.0), ("", None), ("n/a", None)],
)
def test_norm_money(raw: object, want: float | None) -> None:
    assert norm_money(raw) == want


def test_norm_date_only_accepts_iso() -> None:
    assert norm_date("2026-03-14") == "2026-03-14"
    assert norm_date(date(2026, 3, 14)) == "2026-03-14"
    assert norm_date("2026-03-14T00:00:00") == "2026-03-14"
    assert norm_date("14 Mar 2026") is None  # the schema promises ISO: other formats are a real bug


def test_norm_text_casefolds_and_collapses_spaces() -> None:
    assert norm_text("  Pretendco   Catering LTD ") == "pretendco catering ltd"


def test_buckets() -> None:
    assert bucket("1,000.00", 1000, "money") == "right"
    assert bucket("999.00", 1000, "money") == "wrong"
    assert bucket(None, 1000, "money") == "missed"
    assert bucket("PO-1", None, "text") == "extra"
    assert bucket("", None, "text") == "absent"
    assert bucket("14 Mar 2026", "2026-03-14", "date") == "wrong"


def test_rates_from_counts() -> None:
    r = rates(Counter(right=6, wrong=1, missed=2, extra=1, absent=10))
    assert r["accuracy"] == pytest.approx(6 / 10)
    assert r["precision"] == pytest.approx(6 / 8)  # right when filled
    assert r["recall"] == pytest.approx(7 / 9)  # filled when present
    assert rates(Counter())["accuracy"] is None


def test_table_cells_compare_by_row() -> None:
    truth = [{"description": "Paper", "amount": 10}, {"description": "Toner", "amount": 20}]
    pred = [{"description": "paper", "amount": "10.00"}]
    score = score_table(pred, truth, COLUMNS)
    assert (score.right, score.cells, score.perfect) == (2, 4, False)
    assert score_table(truth, truth, COLUMNS).perfect


def test_score_document_and_exact_match() -> None:
    truth = {
        "invoice_number": "INV-1",
        "total": 50.0,
        "issue_date": "2026-01-02",
        "po_number": None,
        "line_items": [{"description": "Paper", "amount": 50.0}],
    }
    perfect = score_document(dict(truth, total="50.00"), truth, SCHEMA)
    assert perfect.exact and perfect.problems == []
    slip = score_document(dict(truth, total=5.0, po_number="PO-9"), truth, SCHEMA)
    assert slip.buckets["total"] == "wrong" and slip.buckets["po_number"] == "extra"
    assert not slip.exact and len(slip.problems) == 2
    nothing = score_document(None, truth, SCHEMA)
    assert nothing.buckets["invoice_number"] == "missed" and nothing.buckets["po_number"] == "absent"


def test_percentile_matches_linear_interpolation() -> None:
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([5.0], 95) == 5.0
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == pytest.approx(9.55)
    assert percentile([], 50) is None


def test_hit_at_k_uses_page_ranges() -> None:
    ranked = [("a.pdf", 1, 1), ("b.pdf", 1, 2), ("c.pdf", 2, 2)]
    assert hit_at_k(ranked, "b.pdf", 2, 2)
    assert not hit_at_k(ranked, "b.pdf", 2, 1)
    assert not hit_at_k(ranked, "c.pdf", 1, 10)  # right document, wrong page

"""One test per check outcome: pass, fail (with the numbers in the message), and warn on missing input."""

from __future__ import annotations

import pytest

import app.verify.checks  # noqa: F401  (importing registers the checks)
from app.domain.checks import VerifyContext
from app.domain.extraction import Evidence, ExtractedField
from app.verify.registry import REGISTRY, CheckInput

from .helpers import LINES, TODAY, check_input, extraction, parsed


def run(check: str, c: CheckInput):
    return REGISTRY[check].fn(c)


def one(check: str, c: CheckInput):
    outcomes = run(check, c)
    assert len(outcomes) == 1, outcomes
    return outcomes[0]


# ---------- schema / required ----------


def test_schema_pass_and_fail() -> None:
    assert one("schema", check_input()).status == "pass"
    bad = extraction(valid=False)
    bad.validation_errors = ["total: not a number"]
    out = one("schema", check_input(ext=bad))
    assert out.status == "fail" and "total: not a number" in out.message


def test_required_uses_schema_required_fields() -> None:
    assert one("required", check_input()).status == "pass"
    out = one("required", check_input(ext=extraction(drop=("invoice_number", "total"))))
    assert out.status == "fail"
    assert out.field_paths == ["invoice_number", "total"]
    assert "invoice number, total" in out.message


def test_required_with_explicit_fields_and_blank_text() -> None:
    out = one("required", check_input({"fields": ["vendor_name"]}, extraction({"vendor_name": "  "})))
    assert out.status == "fail" and out.field_paths == ["vendor_name"]


# ---------- arithmetic ----------


def test_total_arithmetic_pass() -> None:
    out = one("sum_fields", check_input({"parts": ["subtotal", "tax"], "total": "total"}))
    assert out.status == "pass"
    assert "2,592.00" in out.message


def test_total_arithmetic_fail_has_numbers_page_and_expected() -> None:
    ext = extraction({"total": 2952.0}, quotes={"total": "Total 2,952.00"})
    out = one("sum_fields", check_input({"parts": ["subtotal", "tax"], "total": "total"}, ext))
    assert out.status == "fail"
    assert out.message == "Subtotal 2,400.00 + tax 192.00 = 2,592.00, but the total read from page 1 is 2,952.00."
    assert out.expected == 2592.0
    assert out.field_paths == ["total"]


def test_total_arithmetic_tolerance() -> None:
    ext = extraction({"total": 2592.004})
    assert one("sum_fields", check_input({"parts": ["subtotal", "tax"], "total": "total"}, ext)).status == "pass"
    ext = extraction({"total": 2593.0})
    params = {"parts": ["subtotal", "tax"], "total": "total", "tolerance": 1.0}
    assert one("sum_fields", check_input(params, ext)).status == "pass"


def test_total_arithmetic_missing_input_warns() -> None:
    out = one("sum_fields", check_input({"parts": ["subtotal", "tax"], "total": "total"}, extraction(drop=("tax",))))
    assert out.status == "warn" and "tax" in out.message


def test_total_arithmetic_reads_text_amounts() -> None:
    ext = extraction({"subtotal": "2,400.00", "tax": "$192.00"})
    assert one("sum_fields", check_input({"parts": ["subtotal", "tax"], "total": "total"}, ext)).status == "pass"


def test_lines_pass() -> None:
    out = one("line_items_sum", check_input())
    assert out.status == "pass" and "2 lines add up to the subtotal 2,400.00" in out.message


def test_lines_sum_mismatch() -> None:
    out = one("line_items_sum", check_input(ext=extraction({"subtotal": 2500.0})))
    assert out.status == "fail"
    assert out.message == "Lines 2,000.00 + 400.00 = 2,400.00, but the subtotal read from page 1 is 2,500.00."
    assert out.expected == 2400.0


def test_lines_quantity_times_price() -> None:
    lines = [dict(LINES[0], amount=2100.0), LINES[1]]
    outs = run("line_items_sum", check_input(ext=extraction(lines=lines)))
    assert [o.status for o in outs] == ["fail", "fail"]  # the line itself, then the sum
    assert outs[0].message == "Line 1: 2 x 1,000.00 = 2,000.00, but its amount is 2,100.00."
    assert outs[0].field_paths == ["line_items[0].amount"] and outs[0].expected == 2000.0


def test_lines_missing_table_or_subtotal_warns() -> None:
    assert one("line_items_sum", check_input(ext=extraction(lines=[]))).status == "warn"
    out = one("line_items_sum", check_input(ext=extraction(drop=("subtotal",))))
    assert out.status == "warn" and "subtotal" in out.message


# ---------- evidence ----------


def test_evidence_pass() -> None:
    out = one("evidence_quote", check_input())
    assert out.status == "pass" and "All 7 values" in out.message


def test_evidence_quote_not_on_page() -> None:
    ext = extraction(quotes={"tax": "Tax 129.00"})
    out = one("evidence_quote", check_input(ext=ext))
    assert out.status == "fail" and out.field_paths == ["tax"]
    assert '"Tax 129.00" is not on page 1' in out.message


def test_evidence_quote_does_not_hold_value() -> None:
    ext = extraction({"total": 2952.0})  # the quote still says 2,592.00
    out = one("evidence_quote", check_input(ext=ext))
    assert out.status == "fail" and out.field_paths == ["total"]
    assert "does not hold the value 2952.0" in out.message


def test_evidence_date_in_other_format_and_wrong_page() -> None:
    doc = parsed(["Issued Nov 14, 2026", "Total 2,592.00"])
    ext = extraction(drop=("vendor_name", "invoice_number", "due_date", "subtotal", "tax"))
    ext.get("issue_date").evidence = Evidence(page=1, quote="Issued Nov 14, 2026")  # type: ignore[union-attr]
    assert one("evidence_quote", check_input(ext=ext, doc=doc)).status == "pass"
    ext.get("total").evidence = Evidence(page=3, quote="Total 2,592.00")  # type: ignore[union-attr]
    assert "page 3 does not exist" in one("evidence_quote", check_input(ext=ext, doc=doc)).message


def test_evidence_table_cells_use_column_type_and_human_values_are_trusted() -> None:
    ext = extraction(drop=tuple(k for k in ("vendor_name", "invoice_number", "issue_date", "due_date", "subtotal")))
    ext.fields.append(
        ExtractedField(
            path="line_items[0].amount",
            value=2000.0,
            confidence=0.9,
            evidence=Evidence(page=1, quote="Linehaul 2 x 1,000.00 2,000.00"),
        )
    )
    ext.fields.append(ExtractedField(path="currency", value="USD", confidence=1.0, source="human"))
    assert one("evidence_quote", check_input(ext=ext)).status == "pass"


def test_evidence_missing_quote_and_no_values() -> None:
    ext = extraction(drop=("vendor_name", "invoice_number", "issue_date", "due_date", "subtotal", "tax"))
    ext.get("total").evidence = None  # type: ignore[union-attr]
    assert "no quote" in one("evidence_quote", check_input(ext=ext)).message
    empty = extraction(
        drop=tuple(["vendor_name", "invoice_number", "issue_date", "due_date", "subtotal", "tax", "total"])
    )
    assert one("evidence_quote", check_input(ext=empty)).status == "warn"


# ---------- confidence ----------


def test_confidence_pass() -> None:
    assert one("min_confidence", check_input({"min": 0.8})).status == "pass"


def test_confidence_low_on_required_field_only() -> None:
    ext = extraction(confidence={"total": 0.42, "tax": 0.1})  # tax is not required: ignored
    out = one("min_confidence", check_input({"min": 0.8}, ext))
    assert out.status == "fail" and out.field_paths == ["total"]
    assert "total 0.42 < 0.80" in out.message


def test_confidence_low_ocr_line() -> None:
    ext = extraction()
    ext.get("vendor_name").evidence.ocr_confidence = 0.3  # type: ignore[union-attr]
    out = one("min_confidence", check_input({}, ext))
    assert out.status == "fail" and "OCR 0.30 < 0.50" in out.message


def test_confidence_low_quality_page_has_its_own_reason() -> None:
    outs = run("min_confidence", check_input({}, extraction(confidence={"total": 0.5}), parsed(low_quality=True)))
    assert [(o.status, o.reason) for o in outs] == [("fail", None), ("fail", "low quality page")]
    ctx = VerifyContext(today=TODAY, low_quality_pages={1})
    out = run("min_confidence", check_input({}, extraction(), ctx=ctx))[0]
    assert out.reason == "low quality page" and "low-quality page 1" in out.message


# ---------- business ----------


def test_duplicate() -> None:
    assert one("duplicate", check_input()).status == "pass"
    ctx = VerifyContext(today=TODAY, find_duplicate=lambda data: "doc-123")
    out = one("duplicate", check_input(ext=extraction(), ctx=ctx))
    assert (
        out.status == "fail" and "Alder Freight Inc. + ALD-5498 was already received as document doc-123" in out.message
    )
    assert one("duplicate", check_input(ext=extraction(drop=("invoice_number",)))).status == "warn"


def test_not_future() -> None:
    assert one("not_future", check_input({"field": "issue_date"})).status == "pass"
    out = one("not_future", check_input({"field": "issue_date"}, extraction({"issue_date": "2062-11-14"})))
    assert out.status == "fail" and "14 Nov 2062" in out.message
    grace = check_input({"field": "issue_date", "grace_days": 3}, extraction({"issue_date": "2026-12-26"}))
    assert one("not_future", grace).status == "pass"
    assert one("not_future", check_input({"field": "issue_date"}, extraction({"issue_date": "soon"}))).status == "warn"


def test_date_order() -> None:
    params = {"earlier": "issue_date", "later": "due_date"}
    assert one("date_order", check_input(params)).status == "pass"
    out = one("date_order", check_input(params, extraction({"due_date": "2026-10-01"})))
    assert out.status == "fail" and out.message == "The due date 1 Oct 2026 is before the issue date 14 Nov 2026."
    assert one("date_order", check_input(params, extraction(drop=("due_date",)))).status == "warn"


def test_approved_vendor_is_fuzzy() -> None:
    ok = one("approved_vendor", check_input({"vendors": ["ALDER FREIGHT", "Birch Ltd"]}))
    assert ok.status == "pass" and "as ALDER FREIGHT" in ok.message
    typo = one("approved_vendor", check_input({"vendors": ["Alder Frieght LLC"]}))
    assert typo.status == "pass"
    out = one("approved_vendor", check_input({"vendors": ["Birch Ltd"]}))
    assert out.status == "fail" and out.field_paths == ["vendor_name"]
    assert one("approved_vendor", check_input({"vendors": []})).status == "warn"


def test_in_range() -> None:
    assert one("in_range", check_input({"field": "total", "max": 10000})).status == "pass"
    out = one("in_range", check_input({"field": "total", "max": 1000}))
    assert out.status == "fail" and out.message == "The total read from page 1 is 2,592.00, above the limit 1,000.00."
    assert one("in_range", check_input({"field": "total", "min": 5000})).status == "fail"
    assert one("in_range", check_input({"field": "missing"})).status == "warn"


def test_pattern() -> None:
    assert one("pattern", check_input({"field": "invoice_number", "pattern": r"ald-\d{4}"})).status == "pass"
    params = {"field": "invoice_number", "pattern": r"ald-\d{4}", "ignore_case": False}
    assert one("pattern", check_input(params)).status == "fail"
    assert one("pattern", check_input({"field": "invoice_number", "pattern": "("})).status == "warn"
    assert one("pattern", check_input({"field": "po_number", "pattern": ".*"})).status == "warn"


def test_field_equals() -> None:
    ext = extraction()
    ext.data["currency"] = "usd"
    assert one("field_equals", check_input({"field": "currency", "value": "USD"}, ext)).status == "pass"
    out = one("field_equals", check_input({"field": "currency", "value": "EUR"}, ext))
    assert out.status == "fail" and out.expected == "EUR"
    assert one("field_equals", check_input({"field": "total", "value": 2592}, ext)).status == "pass"
    assert one("field_equals", check_input({"field": "currency"}, ext)).status == "warn"


@pytest.mark.parametrize("check", [c for c, s in REGISTRY.items() if s.kind != "cross_document"])
def test_every_document_check_survives_an_empty_extraction(check: str) -> None:
    from app.domain.extraction import ExtractionResult

    empty = ExtractionResult(doc_type="invoice", schema_version=1)
    outs = run(check, check_input({}, empty, parsed([])))
    assert outs and all(o.status in ("warn", "fail", "pass") for o in outs)

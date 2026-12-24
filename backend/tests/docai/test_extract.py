"""Schema-driven extraction with evidence on every value, the quote check, and the LLM gap filler (fakes)."""

from __future__ import annotations

import json

import pytest

from app.docai.extract import extract, locate
from app.docai.templates import TEMPLATES
from app.domain.parsed import ParsedDoc
from app.ports import CostMeter
from tests.docai import samples
from tests.docai.conftest import FakeLLM

INVOICE = TEMPLATES["invoice"]


def _quote_on_page(doc: ParsedDoc, page: int, quote: str) -> bool:
    p = doc.page(page)
    return p is not None and locate(p, quote) is not None


@pytest.mark.parametrize("layout", ["classic", "right", "boxed"])
def test_clean_invoice_all_14_fields_right_with_evidence(text_docs, layout):
    doc = text_docs[layout]
    r = extract(doc, INVOICE)
    assert r.data == samples.INVOICE  # all 14 fields, line items included
    assert r.valid and r.validation_errors == [] and r.dropped == []
    assert len(r.data) == 14
    for f in r.fields:
        ev = f.evidence
        assert ev is not None and ev.page == 1 and ev.box is not None and ev.line_numbers
        assert _quote_on_page(doc, ev.page, ev.quote), f"{f.path}: {ev.quote!r} not on the page"
        assert 0.8 <= f.confidence <= 1.0


def test_evidence_points_at_the_value(text_docs):
    doc = text_docs["classic"]
    r = extract(doc, INVOICE)
    number = r.get("invoice_number")
    assert number.evidence.quote == "Invoice No: KOS-20431" and number.confidence == 0.97
    value_line = next(ln for ln in doc.pages[0].lines if ln.text == "KOS-20431")
    assert number.evidence.box.right == value_line.box.right  # the box covers the label AND the value
    buyer = r.get("buyer_name")
    assert buyer.evidence.quote == "Bill To: Harbor & Pine Distribution" and buyer.value == "Harbor & Pine Distribution"
    vendor = r.get("vendor_name")
    assert vendor.evidence.quote == "Kestrel Office Supply Ltd" and vendor.confidence == 0.85  # the letterhead
    assert r.get("currency").evidence.quote == "USD 1,690.20"  # read from the code in front of the total


def test_line_items_have_per_cell_evidence(text_docs):
    r = extract(text_docs["classic"], INVOICE)
    cell = r.get("line_items[2].amount")
    assert cell is not None and cell.value == 756.0 and cell.source == "table"
    assert cell.evidence.quote == "756.00"
    chair = r.get("line_items[2].description")
    assert chair.evidence.quote == "Task chair, grey"
    assert chair.evidence.box.bottom <= cell.evidence.box.bottom + 0.01  # same row
    paths = [f.path for f in r.fields if f.path.startswith("line_items")]
    assert len(paths) == 12  # 3 rows x 4 columns


def test_scan_gets_fields_right_or_says_it_is_less_sure(scan_doc):
    r = extract(scan_doc, INVOICE)
    right = [k for k, v in samples.INVOICE.items() if r.data.get(k) == v]
    assert len(right) >= 12, f"only {right}"
    for f in r.fields:
        assert f.evidence is not None and f.evidence.box is not None
        assert f.confidence <= 0.97 * f.evidence.ocr_confidence + 0.031  # OCR doubt lowers confidence
    assert r.valid


def test_missing_required_field_is_not_valid():
    from app.domain.parsed import Line, Page

    lines = [Line(page=1, number=1, text="Invoice No: A-100"), Line(page=1, number=2, text="Total: 50.00")]
    doc = ParsedDoc(filename="x", file_type="pdf", pages=[Page(number=1, width=1, height=1, lines=lines)])
    r = extract(doc, INVOICE)
    assert r.data["invoice_number"] == "A-100" and r.data["total"] == 50.0
    assert not r.valid
    assert any(e.startswith("issue_date:") for e in r.validation_errors)
    assert r.get("invoice_number").evidence.box is None  # lines without boxes still get page + quote


def _strip(doc: ParsedDoc, *texts: str) -> ParsedDoc:
    """The same document with some lines removed, so the rules miss those fields."""
    copy = doc.model_copy(deep=True)
    for page in copy.pages:
        page.lines = [ln for ln in page.lines if not any(t in ln.text for t in texts)]
    return copy


def test_llm_fills_only_missing_fields(text_docs):
    doc = _strip(text_docs["classic"], "PO Number:", "Terms:")
    doc.pages[0].lines.append(doc.pages[0].lines[0].model_copy(update={"number": 999, "text": "Order PO-7781"}))
    reply = {
        "fields": {
            "po_number": {"value": "PO-7781", "quote": "Order PO-7781", "page": 1},
            "payment_terms": None,
            "total": {"value": 1.0, "quote": "Total", "page": 1},
        }
    }
    llm = FakeLLM(json.dumps(reply), cost=0.002)
    r = extract(doc, INVOICE, pipeline="rules+llm", llm=llm, meter=CostMeter(1.0))
    assert r.data["po_number"] == "PO-7781" and r.get("po_number").source == "llm"
    assert r.data["total"] == 1690.2 and r.get("total").source == "rules"  # the model's total was never used
    prompt = llm.prompts[0]
    assert "- po_number (text)" in prompt and "- payment_terms (text)" in prompt and "- total " not in prompt
    assert r.cost_usd == pytest.approx(0.002)


def test_llm_value_whose_quote_is_not_on_the_page_is_dropped(text_docs):
    doc = _strip(text_docs["classic"], "PO Number:", "Due Date:")
    reply = {
        "fields": {
            "po_number": {"value": "PO-9999", "quote": "PO Number: PO-9999", "page": 1},
            "due_date": {"value": "2027-02-01", "quote": "Invoice Date:", "page": 1},
        }
    }
    r = extract(doc, INVOICE, pipeline="rules+llm", llm=FakeLLM(json.dumps(reply)))
    assert r.data["po_number"] is None and r.data["due_date"] is None
    reasons = {d.path: d.reason for d in r.dropped}
    assert reasons["po_number"] == "quote not found on page 1"
    assert reasons["due_date"].startswith("quote does not support the value: 2027-02-01 does not appear")


def test_llm_is_not_called_on_the_rules_pipeline_or_without_budget(text_docs):
    doc = _strip(text_docs["classic"], "PO Number:")
    llm = FakeLLM("{}")
    extract(doc, INVOICE, pipeline="rules", llm=llm)
    r = extract(doc, INVOICE, pipeline="rules+llm", llm=llm, meter=CostMeter(0.0))
    assert llm.prompts == [] and "would spend" in r.warnings[0]


def test_broken_llm_reply_is_a_warning_not_a_crash(text_docs):
    doc = _strip(text_docs["classic"], "PO Number:")
    r = extract(doc, INVOICE, pipeline="rules+llm", llm=FakeLLM("sorry, I cannot"))
    assert r.valid and r.warnings[0].startswith("the model could not fill the missing fields")


@pytest.mark.parametrize(
    ("name", "doc_type", "truth"),
    [
        ("claim", "claim_form", samples.CLAIM),
        ("policy", "policy", samples.POLICY),
        ("medical", "medical_report", samples.MEDICAL),
    ],
)
def test_insurance_documents(text_docs, name, doc_type, truth):
    r = extract(text_docs[name], TEMPLATES[doc_type])
    assert r.data == truth and r.valid
    assert all(f.evidence and f.evidence.page == 1 for f in r.fields)


def test_low_quality_page_caps_confidence(text_docs):
    doc = text_docs["classic"].model_copy(deep=True)
    doc.pages[0].low_quality = True
    r = extract(doc, INVOICE)
    assert all(f.confidence <= 0.5 for f in r.fields)
    assert "low quality" in r.warnings[-1]


def test_admin_defined_schema_without_labels_uses_field_names():
    from app.domain.parsed import Line, Page
    from app.domain.schema import DocSchema, FieldSpec

    schema = DocSchema(
        doc_type="delivery_note",
        title="Delivery note",
        fields=[
            FieldSpec(name="order_number", required=True),
            FieldSpec(name="pallets", type="integer"),
            FieldSpec(name="signed", type="boolean"),
            FieldSpec(name="priority", type="enum", enum_values=["low", "high"]),
        ],
    )
    texts = ["Order number: SO-551", "Pallets: 12", "Signed: yes", "Priority: HIGH"]
    lines = [Line(page=1, number=i, text=t) for i, t in enumerate(texts, start=1)]
    doc = ParsedDoc(filename="x", file_type="pdf", pages=[Page(number=1, width=1, height=1, lines=lines)])
    r = extract(doc, schema)
    assert r.data == {"order_number": "SO-551", "pallets": 12, "signed": True, "priority": "high"} and r.valid

"""Free keyword classification with an explicit "unknown", and the LLM fallback (a fake, never paid)."""

from __future__ import annotations

import pytest

from app.docai.classify import classify
from app.docai.templates import TEMPLATES
from app.domain.parsed import Line, Page, ParsedDoc
from app.ports import CostMeter
from tests.docai.conftest import FakeLLM

SCHEMAS = list(TEMPLATES.values())


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("classic", "invoice"),
        ("right", "invoice"),
        ("boxed", "invoice"),
        ("claim", "claim_form"),
        ("policy", "policy"),
        ("medical", "medical_report"),
    ],
)
def test_each_template_is_recognised_without_a_model(text_docs, name, expected):
    c = classify(text_docs[name], SCHEMAS)
    assert c.doc_type == expected and c.method == "keywords"
    assert c.confidence >= 0.8
    assert c.reason.startswith(f"{expected}, keyword score") and "no model needed" in c.reason
    assert set(c.scores) == set(TEMPLATES)


def test_scanned_invoice_is_recognised(scan_doc):
    assert classify(scan_doc, SCHEMAS).doc_type == "invoice"


def test_vendor_letter_is_unknown(text_docs):
    c = classify(text_docs["letter"], SCHEMAS)
    assert c.doc_type == "unknown"
    assert c.reason.startswith("unknown: best keyword score")


def _unsure_doc() -> ParsedDoc:
    """Mentions a patient and a total, but nothing else: keywords cannot be sure."""
    lines = [Line(page=1, number=1, text="Patient visit summary"), Line(page=1, number=2, text="Total 40.00")]
    return ParsedDoc(filename="x.pdf", file_type="pdf", pages=[Page(number=1, width=1, height=1, lines=lines)])


def test_model_decides_only_when_keywords_are_unsure(text_docs):
    llm = FakeLLM('{"doc_type": "medical_report", "confidence": 0.9}')
    c = classify(_unsure_doc(), SCHEMAS, llm=llm, meter=CostMeter(1.0))
    assert c.doc_type == "medical_report" and c.method == "llm" and c.confidence == 0.9
    assert "decided by the model (fake-llm)" in c.reason
    sure = classify(text_docs["classic"], SCHEMAS, llm=llm)
    assert sure.method == "keywords" and len(llm.prompts) == 1  # the clear invoice never reached the model


def test_model_answer_outside_the_types_becomes_unknown():
    c = classify(_unsure_doc(), SCHEMAS, llm=FakeLLM('{"doc_type": "recipe", "confidence": 0.99}'))
    assert c.doc_type == "unknown" and c.method == "llm"


def test_budget_or_broken_reply_falls_back_to_keywords():
    llm = FakeLLM("not json at all")
    c = classify(_unsure_doc(), SCHEMAS, llm=llm)
    assert c.method == "keywords" and "the model could not help" in c.reason
    blocked = FakeLLM('{"doc_type": "invoice", "confidence": 1}')
    c = classify(_unsure_doc(), SCHEMAS, llm=blocked, meter=CostMeter(0.0))
    assert blocked.prompts == [] and "would spend" in c.reason


def test_no_schemas_is_unknown(text_docs):
    c = classify(text_docs["classic"], [])
    assert c.doc_type == "unknown" and "no document types" in c.reason

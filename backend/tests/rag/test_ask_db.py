"""ask.answer: extractive answers cite real pages; the citation check drops quotes not on the page."""

from __future__ import annotations

import json
import uuid

import pytest

from app.db.session import org_session
from app.domain.search import Hit
from app.ports import CostMeter, LLMResponse, ProviderError
from app.rag.ask import NO_ANSWER, PageTexts, answer, cite, parse_llm, sentences

from .helpers import add_document, parsed_doc
from .test_search_db import ALDER

pytestmark = pytest.mark.db


class FakeLLM:
    name = "fake-llm"

    def __init__(self, reply: dict | Exception) -> None:
        self.reply = reply
        self.calls = 0

    def complete_json(self, system: str, user: str, *, schema: dict | None = None) -> LLMResponse:
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return LLMResponse(text=json.dumps(self.reply), cost_usd=0.0012, model="fake")


@pytest.fixture()
def alder(org_id: uuid.UUID) -> uuid.UUID:
    return add_document(org_id, parsed_doc("ALD-5498.pdf", ALDER))


def test_extractive_answer_cites_verified_page(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    with org_session(org_id) as s:
        a = answer(s, org_id, "What are the payment terms?")
    assert a.answered and a.method == "extractive" and a.mode == "keyword" and a.cost_usd == 0
    first = a.sentences[0]
    assert first.text == "Terms: net 30 from invoice date."
    c = first.citations[0]
    assert (c.document_id, c.filename, c.page, c.verified) == (alder, "ALD-5498.pdf", 1, True)
    assert a.passages and a.passages[0].document_id == alder


def test_late_fee_on_page_two(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    with org_session(org_id) as s:
        a = answer(s, org_id, "how much do overdue balances accrue?")
    assert a.sentences[0].citations[0].page == 2
    assert "1.5% per month" in a.sentences[0].text


def test_nothing_relevant_says_so(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    with org_session(org_id) as s:
        a = answer(s, org_id, "Who painted the Mona Lisa?")
    assert a.answered is False and a.sentences[0].text == NO_ANSWER and a.sentences[0].citations == []


def test_citation_check_rejects_a_fake_quote(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    hit = Hit(
        chunk_id=uuid.uuid4(), document_id=alder, filename="ALD-5498.pdf", page_from=1, page_to=2, text="", score=1.0
    )
    with org_session(org_id) as s:
        pages = PageTexts(s, org_id)
        assert cite(pages, hit, "net 30 from invoice date").verified
        assert cite(pages, hit, "Overdue balances accrue 1.5% per month.").page == 2
        fake = cite(pages, hit, "Terms: net 60 from invoice date.")
        assert fake.verified is False
        assert cite(pages, hit, "net 30 from invoice date", page=2).verified is False  # right words, wrong page


def test_llm_answer_keeps_only_checked_citations(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    reply = {
        "answered": True,
        "sentences": [
            {
                "text": "Invoices are due in 30 days.",
                "citations": [{"passage": 1, "quote": "net 30 from invoice date"}],
            },
            {"text": "Payment is due in 60 days.", "citations": [{"passage": 1, "quote": "net 60 days"}]},
            {"text": "Uncited claim.", "citations": []},
            {"text": "Bad passage.", "citations": [{"passage": 99, "quote": "net 30"}]},
        ],
    }
    llm, meter = FakeLLM(reply), CostMeter(1.0)
    with org_session(org_id) as s:
        a = answer(s, org_id, "What are the payment terms?", llm=llm, meter=meter)
    assert a.method == "llm" and a.cost_usd == 0.0012 and meter.spent_usd == 0.0012
    assert [x.text for x in a.sentences] == ["Invoices are due in 30 days."]
    assert a.sentences[0].citations[0].verified and a.sentences[0].citations[0].page == 1


def test_llm_with_no_valid_citation_is_not_an_answer(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    reply = {"answered": True, "sentences": [{"text": "x", "citations": [{"passage": 1, "quote": "invented"}]}]}
    with org_session(org_id) as s:
        a = answer(s, org_id, "payment terms", llm=FakeLLM(reply), meter=CostMeter(1.0))
    assert a.answered is False and a.method == "llm"


@pytest.mark.parametrize("failure", [ProviderError("down"), ValueError("not json")])
def test_llm_failure_or_no_budget_falls_back_to_extractive(org_id: uuid.UUID, alder: uuid.UUID, failure) -> None:
    with org_session(org_id) as s:
        a = answer(s, org_id, "What are the payment terms?", llm=FakeLLM(failure), meter=CostMeter(1.0))
        assert a.method == "extractive" and a.answered
        broke = FakeLLM({"sentences": []})
        b = answer(s, org_id, "What are the payment terms?", llm=broke, meter=CostMeter(0.0))  # cap 0
    assert b.method == "extractive" and broke.calls == 0


def test_sentences_split_and_inline_quotes() -> None:
    units = sentences('Terms apply. Late fees\naccrue monthly.\ntotal: 2592.0 [p.1] "Total 2,592.00"')
    assert units == [
        ("Terms apply.", "Terms apply.", None),
        ("Late fees accrue monthly.", "Late fees accrue monthly.", None),
        ("total: 2592.0", "Total 2,592.00", 1),
    ]


def test_parse_llm_refusal() -> None:
    assert parse_llm(json.dumps({"answered": False, "sentences": [{"text": "x"}]}), [], None) == []  # type: ignore[arg-type]


def test_answer_from_key_values_cites_the_field_quote(org_id: uuid.UUID, alder: uuid.UUID) -> None:
    from app.domain.extraction import Evidence, ExtractedField, ExtractionResult
    from app.rag.chunking import chunk_document
    from app.rag.indexing import index_document

    doc = parsed_doc("ALD-5498.pdf", ALDER)
    ext = ExtractionResult(
        doc_type="invoice",
        schema_version=1,
        fields=[
            ExtractedField(
                path="vendor_name",
                value="Alder Freight Inc.",
                confidence=0.9,
                evidence=Evidence(page=1, quote="Alder Freight Inc."),
            ),
            ExtractedField(  # a forged quote: not on page 1, so it must never be cited
                path="payment_terms", value="net 90", confidence=0.9, evidence=Evidence(page=1, quote="Terms: net 90")
            ),
        ],
    )
    with org_session(org_id) as s:
        index_document(s, org_id, alder, chunk_document(doc, ext), None)
        a = answer(s, org_id, "Which vendor name?")
        quotes = [c.quote for x in answer(s, org_id, "payment terms net").sentences for c in x.citations]
    assert a.sentences[0].text == "vendor name: Alder Freight Inc."
    assert a.sentences[0].citations[0].quote == "Alder Freight Inc." and a.sentences[0].citations[0].verified
    assert "Terms: net 90" not in quotes

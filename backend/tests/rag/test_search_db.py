"""index_document + search (keyword, vector, hybrid, rerank) + filters, on the real Postgres."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.db.models import Case, Chunk, Org
from app.db.session import org_session, system_session
from app.domain.search import ChunkDraft
from app.providers.rerank import LexicalReranker
from app.rag.indexing import index_document
from app.rag.search import Filters, effective_mode, search, vector_search

from .helpers import FakeEmbedder, add_document, parsed_doc

pytestmark = pytest.mark.db

ALDER = [
    ["INVOICE", "Alder Freight Inc.", "PAYMENT TERMS", "Terms: net 30 from invoice date."],
    ["LATE FEES", "Overdue balances accrue 1.5% per month."],
]
BIRCH = [["INVOICE", "Birch Supplies Ltd", "Delivery by courier to the main warehouse."]]


@pytest.fixture()
def docs(org_id: uuid.UUID) -> dict[str, uuid.UUID]:
    emb = FakeEmbedder()
    return {
        "alder": add_document(org_id, parsed_doc("ALD-5498.pdf", ALDER), embedder=emb),
        "birch": add_document(org_id, parsed_doc("BIR-0012.pdf", BIRCH), doc_type="receipt", embedder=emb),
    }


def test_index_replaces_old_chunks(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    with org_session(org_id) as s:
        before = s.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == docs["alder"]))
        assert before == 3
        n = index_document(s, org_id, docs["alder"], [ChunkDraft(page_from=1, page_to=1, kind="text", text="x")], None)
        assert n == 1
        rows = s.scalars(select(Chunk).where(Chunk.document_id == docs["alder"])).all()
        assert [r.text for r in rows] == ["x"] and rows[0].embedding is None


def test_keyword_search_ranks_and_cites_pages(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    with org_session(org_id) as s:
        hits = search(s, org_id, "What are the payment terms?")
    assert hits[0].document_id == docs["alder"] and hits[0].page_from == 1
    assert "net 30" in hits[0].text and hits[0].keyword_rank == 1 and hits[0].vector_rank is None
    assert hits[0].filename == "ALD-5498.pdf"


def test_keyword_search_matches_word_forms_and_ignores_nonsense(org_id: uuid.UUID, docs: dict) -> None:
    with org_session(org_id) as s:
        assert search(s, org_id, "overdue balance")[0].page_from == 2  # "balances" stems to "balanc"
        assert search(s, org_id, "zebra quantum") == []
        assert search(s, org_id, "   ") == []
        assert search(s, org_id, "the of") == []  # only stop words


def test_vector_search_needs_embeddings(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    with org_session(org_id) as s:
        hits = vector_search(s, "courier delivery warehouse", Filters(org_id), 3, FakeEmbedder())
    assert hits[0].document_id == docs["birch"] and hits[0].vector_rank == 1
    assert 0 < hits[0].score <= 1


def test_hybrid_fuses_both_ranks(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    with org_session(org_id) as s:
        hits = search(s, org_id, "late fee overdue balances", mode="hybrid", embedder=FakeEmbedder())
    top = hits[0]
    assert top.page_from == 2 and top.keyword_rank == 1 and top.vector_rank == 1
    assert top.score == pytest.approx(2 / 61, rel=1e-4)


def test_hybrid_rerank_and_fallback_modes(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    emb, rr = FakeEmbedder(), LexicalReranker()
    with org_session(org_id) as s:
        hits = search(s, org_id, "courier warehouse", mode="hybrid_rerank", embedder=emb, reranker=rr, k=2)
        assert hits[0].document_id == docs["birch"] and hits[0].score > hits[-1].score
        keyword_only = search(s, org_id, "courier warehouse", mode="hybrid")  # no embedder: keyword
        assert keyword_only[0].vector_rank is None
    assert effective_mode("hybrid_rerank", emb, None) == "hybrid"
    assert effective_mode("hybrid", None, rr) == "keyword"
    assert effective_mode("hybrid_rerank", emb, rr) == "hybrid_rerank"


def test_filters(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    with system_session() as s:
        case = Case(org_id=org_id, kind="invoice_batch", title="batch")
        s.add(case)
        s.flush()
        case_id = case.id
    in_case = add_document(org_id, parsed_doc("CASE-1.pdf", [["Payment terms: 14 days."]]), case_id=case_id)
    with org_session(org_id) as s:
        assert {h.document_id for h in search(s, org_id, "payment terms", case_id=case_id)} == {in_case}
        only = search(s, org_id, "invoice", document_ids=[docs["birch"]])
        assert {h.document_id for h in only} == {docs["birch"]}
        assert {h.document_id for h in search(s, org_id, "invoice", doc_type="receipt")} == {docs["birch"]}
        assert search(s, org_id, "invoice", document_ids=[]) == []


def test_other_org_never_sees_chunks(org_id: uuid.UUID, docs: dict[str, uuid.UUID]) -> None:
    other = uuid.uuid4()
    with system_session() as s:
        s.add(Org(id=other, name="Other", settings={}))
    with org_session(other) as s:
        assert search(s, other, "payment terms") == []
        assert search(s, org_id, "payment terms") == []  # RLS hides them even if the org id is wrong

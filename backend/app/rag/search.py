"""Search over chunks: keyword (free), vector, hybrid, hybrid + rerank.

    query ─┬─ keyword: Postgres full-text   tsv @@ websearch_to_tsquery    ranked by ts_rank_cd
           │                                 (BM25-like: term counts, closeness, length normalised)
           ├─ vector:  pgvector cosine      embedding <=> query_vector      (needs an embedder)
           │
           ├─ hybrid:  reciprocal rank fusion   score = Σ 1 / (60 + rank in each list)
           │           a chunk near the top of BOTH lists wins, without comparing raw scores
           └─ hybrid_rerank: the fused top N re-scored by a reranker (reads query + passage together)

If the mode asks for something that is off (no embedder -> keyword only; no reranker -> hybrid), search
quietly uses the best mode available; effective_mode() says which one ran, so the UI can show it.

Filters: org (always, even though RLS already applies: two locks), document ids, case, document type.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.search import Hit, SearchMode
from app.ports import EmbeddingPort, RerankerPort

RRF_K = 60  # the constant from the original RRF paper (Cormack et al., 2009)
CANDIDATES = 30  # how many results each list contributes before fusing / reranking
# ts_rank_cd normalisation bit 1: divide by 1 + log(document length), so long chunks don't win by size.
LENGTH_NORMALISATION = 1
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'-]*")


@dataclass(frozen=True)
class Filters:
    org_id: uuid.UUID
    document_ids: list[uuid.UUID] | None = None
    case_id: uuid.UUID | None = None
    doc_type: str | None = None

    def sql(self) -> tuple[str, dict[str, Any]]:
        """WHERE clauses on chunks c JOIN documents d, and their bind values."""
        where = ["c.org_id = :org_id", "d.org_id = :org_id"]
        params: dict[str, Any] = {"org_id": self.org_id}
        if self.document_ids is not None:
            where.append("c.document_id = ANY(:document_ids)")
            params["document_ids"] = list(self.document_ids)
        if self.case_id is not None:
            where.append("d.case_id = :case_id")
            params["case_id"] = self.case_id
        if self.doc_type is not None:
            where.append("d.doc_type = :doc_type")
            params["doc_type"] = self.doc_type
        return " AND ".join(where), params


def or_query(query: str) -> str:
    """ "What are the payment terms?" -> "What or are or the or payment or terms".

    websearch_to_tsquery joins words with AND, so a long question would only match chunks holding
    every word. OR finds any of them; ts_rank_cd still ranks chunks with more (and closer) matches higher.
    Stop words like "what" and "the" are dropped by Postgres itself.
    """
    return " or ".join(_WORD.findall(query))


_SELECT = "SELECT c.id, c.document_id, d.filename, c.page_from, c.page_to, c.text"


def _hits(rows: Any, *, keyword: bool) -> list[Hit]:
    out = []
    for rank, r in enumerate(rows, start=1):
        out.append(
            Hit(
                chunk_id=r.id,
                document_id=r.document_id,
                filename=r.filename,
                page_from=r.page_from,
                page_to=r.page_to,
                text=r.text,
                score=round(float(r.score), 6),
                keyword_rank=rank if keyword else None,
                vector_rank=None if keyword else rank,
            )
        )
    return out


def keyword_search(session: Session, query: str, filters: Filters, limit: int) -> list[Hit]:
    words = or_query(query)
    if not words:
        return []
    where, params = filters.sql()
    sql = text(
        f"""{_SELECT}, ts_rank_cd(c.tsv, q, {LENGTH_NORMALISATION}) AS score
        FROM chunks c JOIN documents d ON d.id = c.document_id,
             websearch_to_tsquery('english', :query) q
        WHERE {where} AND c.tsv @@ q
        ORDER BY score DESC, c.id
        LIMIT :limit"""
    )
    rows = session.execute(sql, {**params, "query": words, "limit": limit})
    return _hits(rows, keyword=True)


def vector_search(session: Session, query: str, filters: Filters, limit: int, embedder: EmbeddingPort) -> list[Hit]:
    """Nearest chunks by cosine distance (`<=>`, served by the HNSW index). score = 1 - distance."""
    vector = embedder.embed([query])[0]
    where, params = filters.sql()
    sql = text(
        f"""{_SELECT}, 1 - (c.embedding <=> CAST(:vector AS vector)) AS score
        FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE {where} AND c.embedding IS NOT NULL
        ORDER BY c.embedding <=> CAST(:vector AS vector), c.id
        LIMIT :limit"""
    )
    rows = session.execute(sql, {**params, "vector": str(list(vector)), "limit": limit})
    return _hits(rows, keyword=False)


def fuse(keyword: list[Hit], vector: list[Hit]) -> list[Hit]:
    """Reciprocal rank fusion: each list votes 1 / (60 + rank); both ranks are kept on the Hit."""
    merged: dict[uuid.UUID, Hit] = {}
    scores: dict[uuid.UUID, float] = {}
    for hits in (keyword, vector):
        for rank, h in enumerate(hits, start=1):
            seen = merged.setdefault(h.chunk_id, h.model_copy())
            seen.keyword_rank = seen.keyword_rank or h.keyword_rank
            seen.vector_rank = seen.vector_rank or h.vector_rank
            scores[h.chunk_id] = scores.get(h.chunk_id, 0.0) + 1.0 / (RRF_K + rank)
    for chunk_id, hit in merged.items():
        hit.score = round(scores[chunk_id], 6)
    return sorted(merged.values(), key=lambda h: (-h.score, str(h.chunk_id)))


def rerank(query: str, hits: list[Hit], reranker: RerankerPort) -> list[Hit]:
    scores = reranker.rerank(query, [h.text for h in hits])
    rescored = [h.model_copy(update={"score": round(float(s), 6)}) for h, s in zip(hits, scores, strict=True)]
    return sorted(rescored, key=lambda h: -h.score)


def effective_mode(mode: SearchMode, embedder: EmbeddingPort | None, reranker: RerankerPort | None) -> SearchMode:
    """The mode that will really run, given which providers are on."""
    if mode == "keyword" or embedder is None:
        return "keyword"
    if mode == "hybrid_rerank" and reranker is not None:
        return "hybrid_rerank"
    return "hybrid"


def search(
    session: Session,
    org_id: uuid.UUID,
    query: str,
    *,
    mode: SearchMode = "keyword",
    k: int = 6,
    document_ids: list[uuid.UUID] | None = None,
    case_id: uuid.UUID | None = None,
    doc_type: str | None = None,
    embedder: EmbeddingPort | None = None,
    reranker: RerankerPort | None = None,
) -> list[Hit]:
    """The top k chunks for a query, best first."""
    if not query.strip() or k <= 0:
        return []
    filters = Filters(org_id, document_ids, case_id, doc_type)
    ran = effective_mode(mode, embedder, reranker)
    if ran == "keyword" or embedder is None:
        return keyword_search(session, query, filters, k)
    pool = max(CANDIDATES, k)
    fused = fuse(keyword_search(session, query, filters, pool), vector_search(session, query, filters, pool, embedder))
    if ran == "hybrid_rerank" and reranker is not None:
        return rerank(query, fused[:pool], reranker)[:k]
    return fused[:k]

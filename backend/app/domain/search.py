"""Search and ask types.

    ParsedDoc ──chunk_document()──▶ [ChunkDraft] ──▶ chunks table (tsvector + embedding)
    question ──search()──▶ [Hit] (BM25 ⊕ vector, fused, reranked) ──answer()──▶ Answer with citations

A citation is only kept when the quoted words are really on the cited page (citation check).
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

ChunkKind = Literal["text", "table", "fields"]
SearchMode = Literal["keyword", "hybrid", "hybrid_rerank"]


class ChunkDraft(BaseModel):
    page_from: int
    page_to: int
    kind: ChunkKind
    text: str
    section: str = ""  # nearest heading, helps the reader and the ranker


class Hit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_from: int
    page_to: int
    text: str
    score: float  # final score after fusion / rerank
    keyword_rank: int | None = None
    vector_rank: int | None = None


class Citation(BaseModel):
    document_id: uuid.UUID
    filename: str
    page: int
    quote: str
    verified: bool  # the quote really is on that page


class AnswerSentence(BaseModel):
    text: str
    citations: list[Citation] = Field(default_factory=list)


class Answer(BaseModel):
    question: str
    sentences: list[AnswerSentence] = Field(default_factory=list)
    passages: list[Hit] = Field(default_factory=list)
    mode: SearchMode = "keyword"
    method: Literal["extractive", "llm"] = "extractive"  # extractive = free, quotes the best passages
    answered: bool = True  # False when nothing relevant was found: we say so instead of guessing
    cost_usd: float = 0.0

"""Write a document's chunks to the `chunks` table, with embeddings when an embedder is given.

    [ChunkDraft] ──▶ DELETE old chunks of this document ──▶ INSERT new ones
                         (re-processing never leaves stale passages behind)
                     embedder? ──▶ embed "section + text" in batches ──▶ chunks.embedding (vector 384)
                     Postgres fills chunks.tsv itself (a generated column) for keyword search

Without an embedder the chunks are still found by keyword search; their embedding stays NULL.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import EMBEDDING_DIM
from app.db.models import Chunk
from app.domain.search import ChunkDraft
from app.ports import EmbeddingPort

EMBED_BATCH = 32  # texts per embed() call: keeps memory flat on long documents


def embedding_text(chunk: ChunkDraft) -> str:
    """What gets embedded: the heading helps the meaning of a short passage ("Exclusions" + "slow leaks")."""
    return f"{chunk.section}\n{chunk.text}" if chunk.section else chunk.text


def embed_all(embedder: EmbeddingPort, texts: list[str]) -> list[list[float]]:
    if embedder.dim != EMBEDDING_DIM:
        raise ValueError(f"{embedder.name} makes {embedder.dim}-dim vectors; the chunks table stores {EMBEDDING_DIM}")
    vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        vectors.extend(embedder.embed(texts[i : i + EMBED_BATCH]))
    return vectors


def index_document(
    session: Session,
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    chunks: list[ChunkDraft],
    embedder: EmbeddingPort | None,
) -> int:
    """Replace this document's chunks; returns how many were written."""
    session.execute(delete(Chunk).where(Chunk.org_id == org_id, Chunk.document_id == document_id))
    vectors = embed_all(embedder, [embedding_text(c) for c in chunks]) if embedder and chunks else None
    for i, c in enumerate(chunks):
        session.add(
            Chunk(
                org_id=org_id,
                document_id=document_id,
                page_from=c.page_from,
                page_to=c.page_to,
                kind=c.kind,
                section=c.section,
                text=c.text,
                embedding=vectors[i] if vectors else None,
            )
        )
    session.flush()
    return len(chunks)

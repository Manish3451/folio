"""Test helpers: a fake embedder (no model download) and rows for documents, pages and lines."""

from __future__ import annotations

import hashlib
import math
import re
import uuid

from app.core.config import EMBEDDING_DIM
from app.db.models import Document, LineRow, PageRow
from app.db.session import system_session
from app.domain.parsed import Line, Page, ParsedDoc
from app.rag.chunking import chunk_document
from app.rag.indexing import index_document


class FakeEmbedder:
    """Bag of words hashed into 384 buckets, normalised: texts sharing words get close vectors.

    Deterministic and instant, so vector search can be tested without the real model.
    """

    name = "fake-hash"
    dim = EMBEDDING_DIM

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


def parsed_doc(filename: str, pages: list[list[str]]) -> ParsedDoc:
    return ParsedDoc(
        filename=filename,
        file_type="pdf",
        pages=[
            Page(number=n, width=612, height=792, lines=[Line(page=n, number=i + 1, text=t) for i, t in enumerate(ls)])
            for n, ls in enumerate(pages, start=1)
        ],
    )


def add_document(
    org_id: uuid.UUID,
    doc: ParsedDoc,
    *,
    doc_type: str = "invoice",
    case_id: uuid.UUID | None = None,
    embedder: FakeEmbedder | None = None,
) -> uuid.UUID:
    """Store a document with its pages and lines, then chunk and index it (like the pipeline does)."""
    doc_id = uuid.uuid4()
    with system_session() as s:
        s.add(
            Document(
                id=doc_id,
                org_id=org_id,
                case_id=case_id,
                filename=doc.filename,
                mime="application/pdf",
                bytes=1,
                sha256=hashlib.sha256(doc_id.bytes).hexdigest(),
                storage_path=f"orgs/{org_id}/documents/{doc_id}/original.pdf",
                status="done",
                doc_type=doc_type,
            )
        )
        s.flush()
        for page in doc.pages:
            row = PageRow(document_id=doc_id, org_id=org_id, number=page.number, width=612, height=792, strategy="text")
            s.add(row)
            s.flush()
            s.add_all(
                LineRow(page_id=row.id, document_id=doc_id, org_id=org_id, number=ln.number, text=ln.text)
                for ln in page.lines
            )
        index_document(s, org_id, doc_id, chunk_document(doc), embedder)
    return doc_id

"""Documents: upload (async ingestion), list, detail, pages, timeline, export, reprocess, delete.

Upload never does slow work. It answers in well under a second:

    POST /v1/documents (Idempotency-Key: abc)
      1. too big?                          ──▶ 413
      2. key "abc" already used here?      ──▶ SAME document_id, idempotent_replay=true, no new job
      3. not a PDF / PNG / JPEG (magic)?   ──▶ 415
      4. same bytes (sha256) in the last DUPLICATE_WINDOW_HOURS? ──▶ that document, duplicate=true, no new job
      5. save original ─▶ row(status=queued) + Job(kind=process) in ONE transaction ─▶ commit ─▶ wake worker ─▶ 202

Why one transaction for row + job: if the API crashes in between there is never a document without a
job (stuck forever) or a job without a document. Why wake AFTER commit: the worker must be able to see it.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.db.models import Document, ReviewItem
from app.docai.reader import sniff_mime
from app.repositories.base import encode_cursor
from app.repositories.documents import DocumentFilters, DocumentRepository
from app.repositories.operations import JobRepository
from app.repositories.review import CaseRepository, ReviewRepository
from app.schemas import api
from app.services import events
from app.services.errors import Conflict, NotFound, PayloadTooLarge, UnsupportedMediaType
from app.services.platform import Platform
from app.services.views import document_detail, document_summaries, event_outs, page_detail
from app.storage import document_prefix, original_path

IN_FLIGHT = ("queued", "reading", "classifying", "extracting", "verifying")


@dataclass
class UploadInput:
    filename: str
    data: bytes
    idempotency_key: str | None = None
    case_id: uuid.UUID | None = None
    pipeline: str = "rules"


def _accepted(doc: Document, *, replay: bool = False, duplicate: bool = False) -> api.UploadAccepted:
    return api.UploadAccepted(
        document_id=doc.id,
        status=doc.status,  # type: ignore[arg-type]
        duplicate=duplicate or doc.duplicate_of is not None,
        duplicate_of=doc.duplicate_of if not duplicate else doc.id,
        idempotent_replay=replay,
    )


def queue_processing(
    session: Session, org_id: uuid.UUID, document_id: uuid.UUID, pipeline: str, *, reread: bool = False
) -> uuid.UUID:
    """Add the process job. `run` ties every stage event of this run together, so a retry can skip done stages."""
    job = JobRepository(session, org_id).add(
        "process",
        document_id=document_id,
        payload={"run": str(uuid.uuid4()), "pipeline": pipeline, "reread": reread},
    )
    return job.id


def upload(session: Session, ctx: OrgContext, platform: Platform, item: UploadInput) -> api.UploadAccepted:
    settings = platform.settings
    repo = DocumentRepository(session, ctx.org_id)
    if len(item.data) > settings.max_upload_mb * 1024 * 1024:
        raise PayloadTooLarge(f"file is larger than {settings.max_upload_mb} MB")
    key = (item.idempotency_key or "").strip() or None
    if key:
        earlier = repo.by_idempotency_key(key)
        if earlier is not None:
            return _accepted(earlier, replay=True)
    mime = sniff_mime(item.data, item.filename)
    if mime is None:
        raise UnsupportedMediaType("only PDF, PNG and JPEG files are accepted")
    if item.case_id is not None and CaseRepository(session, ctx.org_id).get(item.case_id) is None:
        raise NotFound("case not found")
    sha = hashlib.sha256(item.data).hexdigest()
    same = repo.recent_with_sha(sha, settings.duplicate_window_hours)
    if same is not None:
        return _accepted(same, duplicate=True)

    doc_id = uuid.uuid4()
    path = original_path(ctx.org_id, doc_id, mime)
    platform.storage.put(path, item.data, mime)
    doc = Document(
        id=doc_id,
        org_id=ctx.org_id,
        case_id=item.case_id,
        filename=(item.filename or "upload")[:300],
        mime=mime,
        bytes=len(item.data),
        sha256=sha,
        storage_path=path,
        status="queued",
        pipeline=item.pipeline,
        idempotency_key=key,
        created_by=ctx.user_id,
        review_reasons=[],
        cost_usd=0.0,
    )
    session.add(doc)
    try:
        session.flush()
    except IntegrityError:
        # Two uploads with the same key raced; the other one won. Answer like a replay.
        session.rollback()
        platform.storage.delete_prefix(document_prefix(ctx.org_id, doc_id))
        winner = repo.by_idempotency_key(key) if key else None
        if winner is None:
            raise
        return _accepted(winner, replay=True)
    job_id = queue_processing(session, ctx.org_id, doc_id, item.pipeline)
    message = f"original saved, sha256 {sha[:4]}..{sha[-2:]}, {len(item.data):,} bytes"
    if key:
        message += f", idempotency key {key}"
    events.record(
        session,
        ctx.org_id,
        "stored",
        message,
        document_id=doc_id,
        case_id=item.case_id,
        actor_id=ctx.user_id,
        data={"sha256": sha, "bytes": len(item.data), "mime": mime, "idempotency_key": key},
    )
    session.commit()
    platform.dispatcher.notify(job_id)
    return _accepted(doc)


# ---------------- reading ----------------


def get_document(repo: DocumentRepository, document_id: uuid.UUID) -> Document:
    doc = repo.get(document_id)
    if doc is None:
        raise NotFound("document not found")
    return doc


def list_documents(
    session: Session, ctx: OrgContext, filters: DocumentFilters, cursor: str | None, limit: int
) -> api.DocumentPage:
    repo = DocumentRepository(session, ctx.org_id)
    rows = repo.list(filters, cursor, limit)
    more = len(rows) > limit
    rows = rows[:limit]
    counts = repo.status_counts(filters)
    next_cursor = None
    if more and rows:
        next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id)
    return api.DocumentPage(
        items=document_summaries(repo, rows),
        next_cursor=next_cursor,
        counts=api.StatusCounts(
            all=sum(counts.values()),
            done=counts.get("done", 0),
            needs_review=counts.get("needs_review", 0),
            processing=sum(counts.get(s, 0) for s in IN_FLIGHT),
            failed=counts.get("failed", 0),
        ),
    )


def detail(session: Session, ctx: OrgContext, platform: Platform, document_id: uuid.UUID) -> api.DocumentDetail:
    repo = DocumentRepository(session, ctx.org_id)
    doc = get_document(repo, document_id)
    item = ReviewRepository(session, ctx.org_id).open_for_document(doc.id)
    return document_detail(repo, doc, platform.storage, item.id if item else None)


def page(session: Session, ctx: OrgContext, platform: Platform, document_id: uuid.UUID, number: int) -> api.PageDetail:
    repo = DocumentRepository(session, ctx.org_id)
    get_document(repo, document_id)
    row = repo.page(document_id, number)
    if row is None:
        raise NotFound(f"page {number} not found")
    return page_detail(row, repo.lines_of_page(row.id), platform.storage)


def timeline(session: Session, ctx: OrgContext, document_id: uuid.UUID) -> list[api.EventOut]:
    repo = DocumentRepository(session, ctx.org_id)
    get_document(repo, document_id)
    return event_outs(session, repo.events(document_id))


def export_json(session: Session, ctx: OrgContext, document_id: uuid.UUID) -> tuple[str, bytes]:
    """The trusted JSON a downstream system would import: data + the proof for every value + check results."""
    repo = DocumentRepository(session, ctx.org_id)
    doc = get_document(repo, document_id)
    ext = repo.current_extraction(doc.id)
    if ext is None:
        raise Conflict("this document has no extraction yet")
    body = {
        "document_id": str(doc.id),
        "filename": doc.filename,
        "status": doc.status,
        "doc_type": ext.doc_type,
        "schema_version": ext.schema_version,
        "pipeline": ext.pipeline,
        "valid": ext.valid,
        "data": ext.data,
        "evidence": [
            {
                "path": f.path,
                "value": f.value,
                "confidence": f.confidence,
                "page": f.page,
                "box": f.box,
                "quote": f.quote,
                "source": f.source,
            }
            for f in repo.fields(ext.id)
        ],
        "checks": [
            {"name": c.name, "status": c.status, "blocking": c.blocking, "message": c.message}
            for c in repo.checks(ext.id)
        ],
        "review_reasons": list(doc.review_reasons or []),
    }
    stem = doc.filename.rsplit(".", 1)[0] or "document"
    return f"{stem}.json", json.dumps(body, indent=2, default=str).encode()


# ---------------- actions ----------------


def reprocess(
    session: Session, ctx: OrgContext, platform: Platform, document_id: uuid.UUID, body: api.ReprocessRequest
) -> api.UploadAccepted:
    """Run the pipeline again (after a schema or rule change). Pages are reused unless a new reader is asked for."""
    repo = DocumentRepository(session, ctx.org_id)
    doc = get_document(repo, document_id)
    if JobRepository(session, ctx.org_id).active_for_document(doc.id) is not None:
        raise Conflict("this document is already being processed")
    pipeline = body.pipeline or doc.pipeline
    reread = pipeline != doc.pipeline and pipeline in ("vlm+llm", "router")
    open_item = ReviewRepository(session, ctx.org_id).open_for_document(doc.id)
    if open_item is not None:
        session.delete(open_item)
    repo.retire_extractions(doc.id)
    doc.status = "queued"
    doc.pipeline = pipeline
    doc.doc_type = None
    doc.type_confidence = None
    doc.review_reasons = []
    doc.error = None
    doc.done_at = None
    job_id = queue_processing(session, ctx.org_id, doc.id, pipeline, reread=reread)
    events.record(
        session,
        ctx.org_id,
        "reprocess",
        f"reprocess requested with pipeline {pipeline}" + (", pages will be read again" if reread else ""),
        document_id=doc.id,
        actor_id=ctx.user_id,
        data={"pipeline": pipeline, "reread": reread},
    )
    session.commit()
    platform.dispatcher.notify(job_id)
    return _accepted(doc)


def send_to_review(
    session: Session, ctx: OrgContext, document_id: uuid.UUID, body: api.SendToReviewRequest
) -> tuple[ReviewItem, Document]:
    repo = DocumentRepository(session, ctx.org_id)
    doc = get_document(repo, document_id)
    if doc.status in IN_FLIGHT:
        raise Conflict("wait until the document has finished processing")
    reviews = ReviewRepository(session, ctx.org_id)
    item = reviews.open_for_document(doc.id)
    ext = repo.current_extraction(doc.id)
    if item is None:
        item = ReviewItem(
            org_id=ctx.org_id,
            document_id=doc.id,
            case_id=doc.case_id,
            extraction_id=ext.id if ext else None,
            reasons=list(doc.review_reasons or []),
            status="open",
            note=body.note,
        )
        session.add(item)
    elif body.note:
        item.note = body.note
    if doc.status == "done":
        doc.status = "needs_review"
    session.flush()
    session.refresh(item)
    events.record(
        session,
        ctx.org_id,
        "review.requested",
        "sent to review by hand" + (f": {body.note}" if body.note else ""),
        document_id=doc.id,
        actor_id=ctx.user_id,
    )
    return item, doc


def delete_document(session: Session, ctx: OrgContext, platform: Platform, document_id: uuid.UUID) -> None:
    """Delete the row (pages, fields, chunks... cascade) and every stored file of the document."""
    repo = DocumentRepository(session, ctx.org_id)
    doc = get_document(repo, document_id)
    session.delete(doc)
    session.flush()
    platform.storage.delete_prefix(document_prefix(ctx.org_id, doc.id))

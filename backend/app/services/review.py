"""Human review: the queue of doubtful documents and cases, and what a person decides about each.

approve  ─▶ item approved, document done (a person vouched for it)
correct  ─▶ every changed value: a corrections row (future eval data) + the field row becomes source="human"
            ─▶ the SAME checks run again on the corrected data
                 all blocking checks pass ─▶ item corrected, document done
                 still failing            ─▶ item stays open with the new reasons (approve to override)
reject   ─▶ item rejected, document failed ("rejected in review")
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

import pydantic
from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.db.models import Case, Correction, Document, FieldRow, ReviewItem
from app.docai.schema_tools import build_model
from app.domain.extraction import Classification
from app.repositories.accounts import MembersRepository, users_by_id
from app.repositories.base import encode_cursor
from app.repositories.documents import DocumentRepository
from app.repositories.review import CaseRepository, ReviewRepository
from app.schemas import api
from app.services import cases as case_service
from app.services import events, webhooks
from app.services.errors import BadRequest, Conflict, NotFound, Unprocessable
from app.services.platform import Platform
from app.services.verification import check_saved, load_inputs, save_checks
from app.services.views import document_detail, review_item_out
from app.verify.engine import decide

_PATH_PART = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?")


def set_path(data: dict[str, Any], path: str, value: Any) -> None:
    """Write `value` at a field path like "total" or "line_items[2].amount", creating rows as needed."""
    parts = path.split(".")
    node: Any = data
    for i, part in enumerate(parts):
        m = _PATH_PART.fullmatch(part)
        if m is None:
            raise Unprocessable(f"bad field path: {path}")
        name, index = m.group(1), m.group(2)
        last = i == len(parts) - 1
        if index is None:
            if last:
                node[name] = value
                return
            node = node.setdefault(name, {})
            continue
        rows = node.setdefault(name, [])
        if not isinstance(rows, list):
            raise Unprocessable(f"{name} is not a table")
        idx = int(index)
        while len(rows) <= idx:
            rows.append({})
        if last:
            rows[idx] = value
            return
        node = rows[idx]


# ---------------- reading ----------------


def _items_out(session: Session, org_id: uuid.UUID, items: list[ReviewItem]) -> list[api.ReviewItemOut]:
    docs_repo = DocumentRepository(session, org_id)
    cases_repo = CaseRepository(session, org_id)
    doc_ids = [i.document_id for i in items if i.document_id]
    docs = {d: docs_repo.get(d) for d in doc_ids}
    extractions = docs_repo.current_extractions(doc_ids)
    users = users_by_id(session, {i.assigned_to for i in items if i.assigned_to})
    out = []
    for item in items:
        doc = docs.get(item.document_id) if item.document_id else None
        case = cases_repo.get(item.case_id) if item.case_id and doc is None else None
        ext = extractions.get(item.document_id) if item.document_id else None
        vendor = (ext.data or {}).get("vendor_name") if ext else None
        n_docs = len(docs_repo.in_case(case.id)) if case else 0
        assignee = users.get(item.assigned_to) if item.assigned_to else None
        out.append(review_item_out(item, doc, case, assignee, vendor=vendor, case_documents=n_docs))
    return out


def list_items(
    session: Session, ctx: OrgContext, status: str | None, reason: str | None, cursor: str | None, limit: int
) -> api.ReviewPage:
    repo = ReviewRepository(session, ctx.org_id)
    rows = repo.list(status, reason, cursor, limit)
    more = len(rows) > limit
    rows = rows[:limit]
    total, by_reason = repo.counts_by_reason(status)
    return api.ReviewPage(
        items=_items_out(session, ctx.org_id, rows),
        counts=api.ReviewCounts(all=total, by_reason=by_reason),
        next_cursor=encode_cursor(rows[-1].created_at, rows[-1].id) if more and rows else None,
    )


def _get(session: Session, org_id: uuid.UUID, item_id: uuid.UUID) -> ReviewItem:
    item = ReviewRepository(session, org_id).get(item_id)
    if item is None:
        raise NotFound("review item not found")
    return item


def item_out(session: Session, org_id: uuid.UUID, item: ReviewItem) -> api.ReviewItemOut:
    return _items_out(session, org_id, [item])[0]


def detail(session: Session, ctx: OrgContext, platform: Platform, item_id: uuid.UUID) -> api.ReviewItemDetail:
    item = _get(session, ctx.org_id, item_id)
    base = item_out(session, ctx.org_id, item)
    docs = DocumentRepository(session, ctx.org_id)
    document = None
    case = None
    failed: list[api.CheckOut] = []
    if item.document_id:
        doc = docs.get(item.document_id)
        if doc is not None:
            document = document_detail(docs, doc, platform.storage, item.id if item.status == "open" else None)
            if document.extraction:
                failed = [c for c in document.extraction.checks if c.status == "fail"]
    elif item.case_id:
        case = case_service.case_detail(session, ctx.org_id, item.case_id)
        failed = [
            api.CheckOut(
                name=c.name,
                kind="cross_document",
                status=c.status,
                blocking=c.blocking,
                message=c.message,
                reason=c.reason,
                field_paths=c.field_paths,
            )
            for c in case.checks
            if c.status == "fail"
        ]
    return api.ReviewItemDetail(**base.model_dump(), document=document, case=case, failed_checks=failed)


# ---------------- deciding ----------------


def _close(item: ReviewItem, status: str, ctx: OrgContext, note: str) -> None:
    item.status = status
    item.closed_at = datetime.now(UTC)
    item.closed_by = ctx.user_id
    if note:
        item.note = note


def _finish_document(
    session: Session, ctx: OrgContext, doc: Document, status: str, error: str | None = None
) -> list[uuid.UUID]:
    doc.status = status
    doc.error = error
    doc.done_at = datetime.now(UTC)
    if status == "done":
        doc.review_reasons = []
    session.flush()
    event = {"done": "document.done", "failed": "document.failed"}.get(status, "document.needs_review")
    job_ids = webhooks.enqueue(session, ctx.org_id, event, webhooks.document_payload(doc))
    if doc.case_id:
        job_ids += case_service.recheck(session, ctx.org_id, doc.case_id)
    return job_ids


def _apply_corrections(
    session: Session, ctx: OrgContext, item: ReviewItem, doc: Document, corrections: list[api.CorrectionIn], note: str
) -> list[uuid.UUID]:
    inputs = load_inputs(session, ctx.org_id, doc)
    if inputs is None:
        raise Conflict("this document has no extraction to correct (approve or reject it instead)")
    ext = inputs.extraction
    rows = {f.path: f for f in DocumentRepository(session, ctx.org_id).fields(ext.id)}
    data = dict(ext.data or {})
    changes = []
    for c in corrections:
        row = rows.get(c.path)
        old = row.value if row else None
        if row is None:
            row = FieldRow(extraction_id=ext.id, org_id=ctx.org_id, path=c.path, confidence=1.0, source="human")
            session.add(row)
        row.value = c.value
        row.source = "human"
        row.confidence = 1.0
        session.flush()
        set_path(data, c.path, c.value)
        session.add(
            Correction(
                org_id=ctx.org_id,
                review_item_id=item.id,
                document_id=doc.id,
                field_id=row.id,
                path=c.path,
                old_value=old,
                new_value=c.value,
                reason=note,
                user_id=ctx.user_id,
            )
        )
        changes.append(f"{c.path} changed from {old!r} to {c.value!r}")
    ext.data = data
    try:
        build_model(inputs.schema).model_validate(data)
        ext.valid, ext.validation_errors = True, []
    except pydantic.ValidationError as e:
        ext.valid = False
        ext.validation_errors = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
    session.flush()

    fresh = load_inputs(session, ctx.org_id, doc) or inputs
    checks = check_saved(session, ctx.org_id, doc, fresh)
    save_checks(session, ctx.org_id, ext.id, checks)
    classification = Classification.model_validate(ext.classification or {"doc_type": ext.doc_type, "confidence": 1})
    decision = decide(checks, classification)
    events.record(
        session,
        ctx.org_id,
        "review.corrected",
        "; ".join(changes) + f". Checks run again: {decision.status.replace('_', ' ')}",
        document_id=doc.id,
        actor_id=ctx.user_id,
        data={"paths": [c.path for c in corrections], "reasons": list(decision.reasons)},
    )
    if decision.status == "done":
        _close(item, "corrected", ctx, note)
        return _finish_document(session, ctx, doc, "done")
    item.reasons = list(decision.reasons)
    doc.review_reasons = list(decision.reasons)
    if note:
        item.note = note
    session.flush()
    return []


def decide_item(
    session: Session, ctx: OrgContext, item_id: uuid.UUID, body: api.ReviewDecision
) -> tuple[api.ReviewItemOut, list[uuid.UUID]]:
    """Apply a reviewer's decision. Returns the item and the webhook job ids to notify after commit."""
    item = _get(session, ctx.org_id, item_id)
    if item.status != "open":
        raise Conflict(f"this item is already {item.status}")
    doc = DocumentRepository(session, ctx.org_id).get(item.document_id) if item.document_id else None
    case: Case | None = (
        None if doc else (CaseRepository(session, ctx.org_id).get(item.case_id) if item.case_id else None)
    )
    job_ids: list[uuid.UUID] = []
    if body.action == "correct":
        if not body.corrections:
            raise Unprocessable("send at least one correction, or approve instead")
        if doc is None:
            raise BadRequest("case items cannot be corrected here; correct the document that is wrong")
        job_ids = _apply_corrections(session, ctx, item, doc, body.corrections, body.note)
    elif body.action == "approve":
        _close(item, "approved", ctx, body.note)
        if doc is not None:
            job_ids = _finish_document(session, ctx, doc, "done")
        elif case is not None:
            case.status = "done"
        events.record(
            session,
            ctx.org_id,
            "review.approved",
            "approved" + (f": {body.note}" if body.note else ""),
            document_id=item.document_id if doc else None,
            case_id=item.case_id,
            actor_id=ctx.user_id,
        )
    else:
        _close(item, "rejected", ctx, body.note)
        if doc is not None:
            reason = "rejected in review" + (f": {body.note}" if body.note else "")
            job_ids = _finish_document(session, ctx, doc, "failed", error=reason)
        elif case is not None:
            case.status = "open"
        events.record(
            session,
            ctx.org_id,
            "review.rejected",
            "rejected" + (f": {body.note}" if body.note else ""),
            document_id=item.document_id if doc else None,
            case_id=item.case_id,
            actor_id=ctx.user_id,
        )
    session.flush()
    return item_out(session, ctx.org_id, item), job_ids


def assign(session: Session, ctx: OrgContext, item_id: uuid.UUID, body: api.AssignRequest) -> api.ReviewItemOut:
    item = _get(session, ctx.org_id, item_id)
    if body.user_id is not None and MembersRepository(session, ctx.org_id).membership(body.user_id) is None:
        raise BadRequest("that person is not a member of this organisation")
    item.assigned_to = body.user_id
    session.flush()
    return item_out(session, ctx.org_id, item)

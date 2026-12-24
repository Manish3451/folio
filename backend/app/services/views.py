"""Build the API response bodies (app/schemas/api.py) from database rows.

One place for this so every route shows a document, a check or a review item the same way, and the
list endpoints load related rows in batches (one query for all pages, not one per document).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.auth.api_keys import display
from app.db.models import (
    ApiKey,
    Case,
    CaseCheck,
    CheckRow,
    Document,
    EvalRun,
    Event,
    Extraction,
    FieldRow,
    LineRow,
    Org,
    PageRow,
    ReviewItem,
    Rule,
    SchemaRow,
    User,
    Webhook,
    WebhookDelivery,
)
from app.domain.extraction import Classification
from app.domain.schema import DocSchema
from app.ports import StoragePort
from app.repositories.accounts import users_by_id
from app.repositories.documents import DocumentRepository
from app.repositories.mappers import box_of, dropped_values
from app.repositories.operations import WebhookRepository
from app.schemas import api

SIGNED_URL_SECONDS = 600


def org_out(org: Org) -> api.OrgOut:
    return api.OrgOut(
        id=org.id,
        name=org.name,
        plan=org.plan,
        region=org.region,
        settings=org.settings or {},
        created_at=org.created_at,
    )


def user_out(user: User | None) -> api.UserOut | None:
    return api.UserOut(id=user.id, email=user.email, name=user.name) if user else None


# ---------------- documents ----------------


def _summary(doc: Document, pages: list[PageRow], checks: list[CheckRow]) -> dict[str, Any]:
    strategies: list[str] = []
    for p in pages:
        if p.strategy not in strategies:
            strategies.append(p.strategy)
    return {
        "id": doc.id,
        "filename": doc.filename,
        "mime": doc.mime,
        "bytes": doc.bytes,
        "status": doc.status,
        "doc_type": doc.doc_type,
        "type_confidence": doc.type_confidence,
        "page_count": doc.page_count,
        "strategies": strategies,
        "checks_passed": sum(1 for c in checks if c.status == "pass"),
        "checks_total": len(checks),
        "review_reasons": list(doc.review_reasons or []),
        "case_id": doc.case_id,
        "duplicate_of": doc.duplicate_of,
        "error": doc.error,
        "cost_usd": round(doc.cost_usd or 0.0, 6),
        "created_at": doc.created_at,
        "done_at": doc.done_at,
    }


def document_summaries(repo: DocumentRepository, docs: list[Document]) -> list[api.DocumentSummary]:
    ids = [d.id for d in docs]
    pages = repo.pages_for(ids)
    extractions = repo.current_extractions(ids)
    checks = repo.checks_for([e.id for e in extractions.values()])
    out = []
    for d in docs:
        ext = extractions.get(d.id)
        out.append(api.DocumentSummary(**_summary(d, pages.get(d.id, []), checks.get(ext.id, []) if ext else [])))
    return out


def page_summary(p: PageRow) -> api.PageSummary:
    return api.PageSummary(
        number=p.number,
        width=p.width,
        height=p.height,
        angle=p.angle,
        strategy=p.strategy,  # type: ignore[arg-type]
        strategy_reason=p.strategy_reason,
        mean_confidence=p.mean_confidence,
        low_quality=p.low_quality,
        seconds=p.seconds,
    )


def page_detail(p: PageRow, lines: list[LineRow], storage: StoragePort) -> api.PageDetail:
    url = storage.signed_url(p.image_path, SIGNED_URL_SECONDS) if p.image_path else None
    return api.PageDetail(
        **page_summary(p).model_dump(),
        image_url=url,
        lines=[
            api.LineOut(number=ln.number, text=ln.text, confidence=ln.confidence, box=box_of(ln.box)) for ln in lines
        ],
    )


def check_out(c: CheckRow) -> api.CheckOut:
    return api.CheckOut(
        name=c.name,
        kind=c.kind,  # type: ignore[arg-type]
        status=c.status,  # type: ignore[arg-type]
        blocking=c.blocking,
        message=c.message,
        reason=c.reason,  # type: ignore[arg-type]
        field_paths=list(c.field_paths or []),
        expected=c.expected,
    )


def _mentions(path: str, check: CheckRow) -> bool:
    """A check mentions a field when it names that path, or its table (line_items covers line_items[2].amount)."""
    return any(path == p or path.startswith(p + "[") or path.startswith(p + ".") for p in check.field_paths or [])


def field_out(f: FieldRow, checks: list[CheckRow]) -> api.FieldOut:
    return api.FieldOut(
        id=f.id,
        path=f.path,
        value=f.value,
        confidence=f.confidence,
        page=f.page,
        box=box_of(f.box),
        quote=f.quote,
        ocr_confidence=f.ocr_confidence,
        source=f.source,  # type: ignore[arg-type]
        checks=[c.name for c in checks if _mentions(f.path, c)],
    )


def extraction_out(ext: Extraction, fields: list[FieldRow], checks: list[CheckRow]) -> api.ExtractionOut:
    classification = (
        Classification.model_validate(ext.classification)
        if ext.classification
        else Classification(doc_type=ext.doc_type, confidence=1.0)
    )
    return api.ExtractionOut(
        id=ext.id,
        doc_type=ext.doc_type,
        schema_version=ext.schema_version,
        pipeline=ext.pipeline,  # type: ignore[arg-type]
        classification=classification,
        data=ext.data or {},
        valid=ext.valid,
        validation_errors=list(ext.validation_errors or []),
        warnings=list(ext.warnings or []),
        dropped=dropped_values(ext),
        fields=[field_out(f, checks) for f in fields],
        checks=[check_out(c) for c in checks],
        cost_usd=round(ext.cost_usd or 0.0, 6),
        seconds=ext.seconds,
        created_at=ext.created_at,
    )


def document_detail(
    repo: DocumentRepository, doc: Document, storage: StoragePort, review_item_id: uuid.UUID | None
) -> api.DocumentDetail:
    pages = repo.pages(doc.id)
    ext = repo.current_extraction(doc.id)
    checks = repo.checks(ext.id) if ext else []
    fields = repo.fields(ext.id) if ext else []
    return api.DocumentDetail(
        **_summary(doc, pages, checks),
        pages=[page_summary(p) for p in pages],
        extraction=extraction_out(ext, fields, checks) if ext else None,
        review_item_id=review_item_id,
        original_url=storage.signed_url(doc.storage_path, SIGNED_URL_SECONDS),
    )


def event_outs(session: Session, events: list[Event]) -> list[api.EventOut]:
    users = users_by_id(session, {e.actor_id for e in events if e.actor_id})
    out = []
    for e in events:
        actor = users.get(e.actor_id) if e.actor_id else None
        data = {k: v for k, v in (e.data or {}).items() if k != "run"}
        out.append(
            api.EventOut(
                id=e.id,
                kind=e.kind,
                message=e.message,
                data=data,
                duration_ms=e.duration_ms,
                actor_email=actor.email if actor else None,
                created_at=e.created_at,
            )
        )
    return out


# ---------------- cases and review ----------------


def case_check_out(c: CaseCheck) -> api.CaseCheckOut:
    return api.CaseCheckOut(
        name=c.name,
        status=c.status,  # type: ignore[arg-type]
        blocking=c.blocking,
        message=c.message,
        reason=c.reason,  # type: ignore[arg-type]
        field_paths=list(c.field_paths or []),
    )


def case_summary(case: Case, docs: list[Document], checks: list[CaseCheck]) -> api.CaseSummary:
    return api.CaseSummary(
        id=case.id,
        kind=case.kind,
        title=case.title,
        status=case.status,  # type: ignore[arg-type]
        documents=len(docs),
        pages=sum(d.page_count or 0 for d in docs),
        checks_passed=sum(1 for c in checks if c.status == "pass"),
        checks_failed=sum(1 for c in checks if c.status == "fail"),
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


def review_item_out(
    item: ReviewItem,
    doc: Document | None,
    case: Case | None,
    assignee: User | None,
    vendor: str | None = None,
    case_documents: int = 0,
) -> api.ReviewItemOut:
    if doc is not None:
        title = doc.filename
        kind = (doc.doc_type or "unknown type").replace("_", " ")
        subtitle = f"{vendor}, {kind}" if vendor else kind
    elif case is not None:
        title = case.title
        subtitle = f"case, {case_documents} document{'s' if case_documents != 1 else ''}"
    else:
        title, subtitle = "deleted", ""
    return api.ReviewItemOut(
        id=item.id,
        document_id=item.document_id,
        case_id=item.case_id,
        title=title,
        subtitle=subtitle,
        reasons=[r for r in item.reasons or []],  # type: ignore[misc]
        status=item.status,  # type: ignore[arg-type]
        assigned_to=user_out(assignee),
        note=item.note or "",
        created_at=item.created_at,
        closed_at=item.closed_at,
    )


# ---------------- configuration ----------------


def schema_summary(row: SchemaRow) -> api.SchemaSummary:
    return api.SchemaSummary(
        id=row.id,
        doc_type=row.doc_type,
        title=row.title,
        version=row.version,
        fields=len((row.definition or {}).get("fields", [])),
        is_template=row.is_template,
        is_active=row.is_active,
        created_at=row.created_at,
    )


def schema_out(row: SchemaRow, versions: list[int]) -> api.SchemaOut:
    definition = DocSchema.model_validate(row.definition).model_copy(update={"version": row.version})
    return api.SchemaOut(
        **schema_summary(row).model_dump(), definition=definition, json_schema=row.json_schema, versions=versions
    )


def rule_out(r: Rule) -> api.RuleOut:
    return api.RuleOut(
        id=r.id,
        doc_type=r.doc_type,
        name=r.name,
        kind=r.kind,  # type: ignore[arg-type]
        check=r.check,
        params=r.params or {},
        blocking=r.blocking,
        enabled=r.enabled,
        description=r.description,
        updated_at=r.updated_at,
    )


def eval_run_out(run: EvalRun) -> api.EvalRunOut:
    return api.EvalRunOut(
        id=run.id,
        dataset=run.dataset,
        pipeline=run.pipeline,
        status=run.status,  # type: ignore[arg-type]
        synthetic=run.synthetic,
        documents=run.documents,
        metrics=api.EvalMetrics.model_validate(run.metrics or {}),
        per_field={k: float(v) for k, v in (run.per_field or {}).items()},
        error=run.error,
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


# ---------------- integrations ----------------


def api_key_out(key: ApiKey, creator: User | None) -> api.ApiKeyOut:
    return api.ApiKeyOut(
        id=key.id,
        name=key.name,
        display=display(key.last4),
        role=key.role,  # type: ignore[arg-type]
        created_by=creator.email if creator else None,
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        revoked_at=key.revoked_at,
    )


def webhook_out(repo: WebhookRepository, hook: Webhook) -> api.WebhookOut:
    return api.WebhookOut(
        id=hook.id,
        url=hook.url,
        events=list(hook.events),  # type: ignore[arg-type]
        enabled=hook.enabled,
        created_at=hook.created_at,
        last_status=repo.last_status(hook.id),  # type: ignore[arg-type]
        failed_recent=repo.failed_recent(hook.id),
    )


def delivery_out(d: WebhookDelivery) -> api.WebhookDeliveryOut:
    return api.WebhookDeliveryOut(
        id=d.id,
        event=d.event,
        status=d.status,  # type: ignore[arg-type]
        attempts=d.attempts,
        response_code=d.response_code,
        error=d.error,
        created_at=d.created_at,
        delivered_at=d.delivered_at,
    )

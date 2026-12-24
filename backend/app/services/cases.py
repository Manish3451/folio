"""Cases: several documents that must agree with each other (one insurance claim = claim form + policy +
medical report + invoices).

Cross-document checks run whenever a case document finishes, and on demand:

    documents of the case (current extractions) ─▶ CaseDoc[] ─▶ run_case_checks(docs, "case" rules)
        ─▶ case_checks rows (replace the last run)
        ─▶ case status: any failed blocking check ─▶ needs_review (+ a case review item)
                        all documents done        ─▶ done
                        otherwise                 ─▶ open
        ─▶ case.updated webhook when the status changed
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.db.models import Case, CaseCheck, ReviewItem
from app.repositories import mappers
from app.repositories.documents import DocumentRepository
from app.repositories.review import CaseRepository, ReviewRepository
from app.schemas import api
from app.services import events, webhooks
from app.services.errors import NotFound
from app.services.verification import org_rules
from app.services.views import case_check_out, case_summary, document_summaries
from app.verify.case import CaseDoc, case_facts, run_case_checks

IN_FLIGHT = ("queued", "reading", "classifying", "extracting", "verifying")


def create_case(session: Session, ctx: OrgContext, body: api.CaseCreate) -> api.CaseSummary:
    case = Case(org_id=ctx.org_id, kind=body.kind, title=body.title.strip(), status="open", created_by=ctx.user_id)
    session.add(case)
    session.flush()
    events.record(
        session, ctx.org_id, "case.created", f"case {case.title} opened", case_id=case.id, actor_id=ctx.user_id
    )
    session.refresh(case)
    return case_summary(case, [], [])


def list_cases(session: Session, ctx: OrgContext) -> list[api.CaseSummary]:
    cases = CaseRepository(session, ctx.org_id)
    docs = DocumentRepository(session, ctx.org_id)
    rows = cases.list()
    checks = cases.checks_for([c.id for c in rows])
    return [case_summary(c, docs.in_case(c.id), checks.get(c.id, [])) for c in rows]


def get_case(session: Session, org_id: uuid.UUID, case_id: uuid.UUID) -> Case:
    case = CaseRepository(session, org_id).get(case_id)
    if case is None:
        raise NotFound("case not found")
    return case


def _case_docs(session: Session, org_id: uuid.UUID, case_id: uuid.UUID) -> list[CaseDoc]:
    repo = DocumentRepository(session, org_id)
    docs = [d for d in repo.in_case(case_id) if d.status != "failed"]
    extractions = repo.current_extractions([d.id for d in docs])
    fields = repo.fields_for([e.id for e in extractions.values()])
    out = []
    for d in docs:
        ext = extractions.get(d.id)
        if ext is None:
            continue
        out.append(
            CaseDoc(
                document_id=d.id,
                filename=d.filename,
                doc_type=ext.doc_type,
                data=ext.data or {},
                fields=[mappers.extracted_field(f) for f in fields.get(ext.id, [])],
            )
        )
    return out


def case_detail(session: Session, org_id: uuid.UUID, case_id: uuid.UUID) -> api.CaseDetail:
    case = get_case(session, org_id, case_id)
    repo = DocumentRepository(session, org_id)
    docs = repo.in_case(case.id)
    checks = CaseRepository(session, org_id).checks(case.id)
    return api.CaseDetail(
        **case_summary(case, docs, checks).model_dump(),
        items=document_summaries(repo, docs),
        checks=[case_check_out(c) for c in checks],
        facts=case_facts(_case_docs(session, org_id, case.id)),
    )


def recheck(session: Session, org_id: uuid.UUID, case_id: uuid.UUID) -> list[uuid.UUID]:
    """Re-run the cross-document checks. Returns webhook job ids to notify after commit."""
    case = get_case(session, org_id, case_id)
    case_docs = _case_docs(session, org_id, case.id)
    results = run_case_checks(case_docs, org_rules(session, org_id, "case")) if case_docs else []
    CaseRepository(session, org_id).replace_checks(
        case.id,
        [
            CaseCheck(
                case_id=case.id,
                org_id=org_id,
                name=r.name,
                status=r.status,
                blocking=r.blocking,
                message=r.message,
                reason=r.reason,
                field_paths=list(r.field_paths),
            )
            for r in results
        ],
    )
    failed = [r for r in results if r.blocking and r.status == "fail"]
    statuses = [d.status for d in DocumentRepository(session, org_id).in_case(case.id)]
    if failed:
        new_status = "needs_review"
    elif statuses and all(s == "done" for s in statuses):
        new_status = "done"
    else:
        new_status = "open"
    reviews = ReviewRepository(session, org_id)
    if failed and reviews.open_for_case(case.id) is None:
        reasons = sorted({r.reason or "case mismatch" for r in failed})
        session.add(ReviewItem(org_id=org_id, case_id=case.id, reasons=reasons, status="open"))
    summary = f"{len(results) - len(failed)} of {len(results)} cross-document checks passed"
    if failed:
        summary += "; failed: " + ", ".join(r.name for r in failed)
    events.record(session, org_id, "case.checked", summary, case_id=case.id, data={"status": new_status})
    job_ids: list[uuid.UUID] = []
    if new_status != case.status:
        case.status = new_status
        job_ids = webhooks.enqueue(
            session,
            org_id,
            "case.updated",
            {
                "case_id": str(case.id),
                "title": case.title,
                "status": new_status,
                "failed_checks": [r.name for r in failed],
            },
        )
    session.flush()
    return job_ids

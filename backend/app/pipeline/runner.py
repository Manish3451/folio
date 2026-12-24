"""Run the stages of one document, one short transaction each.

    for stage in read, classify, extract, verify, index, finalize:
        tx 1: already done in this run?  ─▶ load its output, next stage
              else set document.status (so the board shows "reading", "extracting", ...)
        tx 2: stage.run()  +  its Event (message, duration_ms)  +  cost added to document and usage
        after commit: wake any webhook jobs the stage queued

Why short transactions: a long OCR job must not hold locks, and the board must see progress.
Why tx 2 holds output AND event together: a crash leaves either both or neither, so a retry knows
exactly where to continue, and never pays twice for a stage that finished.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any

from app.db.models import Org
from app.db.session import org_session
from app.pipeline.context import PermanentFailure, RunState
from app.pipeline.stages import STAGES
from app.ports import CostMeter
from app.repositories.documents import DocumentRepository
from app.repositories.operations import UsageRepository
from app.services import events, webhooks
from app.services.orgs import spend_cap
from app.services.platform import Platform


def _start(platform: Platform, org_id: uuid.UUID, document_id: uuid.UUID, payload: dict[str, Any]) -> RunState | None:
    with org_session(org_id) as s:
        doc = DocumentRepository(s, org_id).get(document_id)
        org = s.get(Org, org_id)
        if doc is None or org is None:
            return None
        return RunState(
            platform=platform,
            org_id=org_id,
            document_id=document_id,
            run=str(payload.get("run") or document_id),
            pipeline=str(payload.get("pipeline") or doc.pipeline),
            reread=bool(payload.get("reread")),
            org_settings=dict(org.settings or {}),
            meter=CostMeter(spend_cap(s, platform.settings, org)),
        )


def run_document(platform: Platform, org_id: uuid.UUID, document_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Process one document through every stage. Raises on failure; the worker decides retry or fail."""
    run = _start(platform, org_id, document_id, payload)
    if run is None:
        return  # deleted before we got to it: nothing to do
    for stage in STAGES:
        with org_session(org_id) as s:
            if stage.is_done(s, run):
                stage.restore(s, run)
                continue
            doc = DocumentRepository(s, org_id).get(document_id)
            if doc is None:
                raise PermanentFailure("the document was deleted while it was being processed")
            if stage.status:
                doc.status = stage.status
            if doc.started_at is None:
                doc.started_at = datetime.now(UTC)
        with org_session(org_id) as s:
            spent_before = run.meter.spent_usd
            started = time.perf_counter()
            outcome = stage.run(s, run)
            duration_ms = int((time.perf_counter() - started) * 1000)
            cost = run.meter.spent_usd - spent_before
            if cost:
                doc = DocumentRepository(s, org_id).get(document_id)
                if doc is not None:
                    doc.cost_usd = (doc.cost_usd or 0.0) + cost
                UsageRepository(s, org_id).add(datetime.now(UTC).date(), cost_usd=cost)
            events.record(
                s,
                org_id,
                stage.name,
                outcome.message,
                document_id=document_id,
                duration_ms=duration_ms,
                data={"run": run.run, "cost_usd": round(cost, 6), **outcome.data},
            )
        _notify(platform, run.jobs_to_notify)


def _notify(platform: Platform, job_ids: list[uuid.UUID]) -> None:
    while job_ids:
        platform.dispatcher.notify(job_ids.pop())


def fail_document(platform: Platform, org_id: uuid.UUID, document_id: uuid.UUID, error: str) -> None:
    """The last attempt failed (or retrying cannot help): status failed, a readable error, a webhook."""
    jobs: list[uuid.UUID] = []
    with org_session(org_id) as s:
        doc = DocumentRepository(s, org_id).get(document_id)
        if doc is None:
            return
        doc.status = "failed"
        doc.error = error
        doc.done_at = datetime.now(UTC)
        events.record(s, org_id, "failed", error, document_id=document_id)
        s.flush()
        jobs = webhooks.enqueue(s, org_id, "document.failed", webhooks.document_payload(doc))
    _notify(platform, jobs)

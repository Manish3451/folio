"""Eval runs from the UI: queue a run, the worker scores it with EV's runner, metrics are stored.

    POST /v1/evals/run ─▶ EvalRun(queued) + Job(kind="eval") ─▶ worker: run_eval(dataset, pipeline, limit)
                                                                 ─▶ metrics + per-field accuracy saved, status done

Paid pipelines (B, C, D) are refused up front unless the server has a paid model AND a dollar cap, so a
click can never spend money by surprise. Every number shown is a real measured one on SYNTHETIC data.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.core.config import Settings
from app.db.models import EvalRun
from app.repositories.operations import EvalRepository, JobRepository
from app.repositories.review import ReviewRepository
from app.schemas import api
from app.services import events
from app.services.errors import BadRequest, NotFound
from app.services.views import eval_run_out

PAID_PIPELINES = ("B", "C", "D")


def list_runs(session: Session, ctx: OrgContext) -> list[api.EvalRunOut]:
    return [eval_run_out(r) for r in EvalRepository(session, ctx.org_id).list()]


def get_run(session: Session, ctx: OrgContext, run_id: uuid.UUID) -> api.EvalRunOut:
    run = EvalRepository(session, ctx.org_id).get(run_id)
    if run is None:
        raise NotFound("eval run not found")
    return eval_run_out(run)


def start_run(
    session: Session, ctx: OrgContext, settings: Settings, body: api.EvalRunRequest
) -> tuple[api.EvalRunOut, uuid.UUID]:
    if body.pipeline in PAID_PIPELINES and not settings.paid_llm_on:
        raise BadRequest(f"pipeline {body.pipeline} uses a paid model, which is switched off on this server")
    run = EvalRun(org_id=ctx.org_id, dataset=body.dataset, pipeline=body.pipeline, status="queued", synthetic=True)
    session.add(run)
    session.flush()
    job = JobRepository(session, ctx.org_id).add(
        "eval",
        payload={"eval_run_id": str(run.id), "dataset": body.dataset, "pipeline": body.pipeline, "limit": body.limit},
    )
    events.record(
        session, ctx.org_id, "eval.queued", f"eval {body.pipeline} on {body.dataset} queued", actor_id=ctx.user_id
    )
    session.refresh(run)
    return eval_run_out(run), job.id


def run_job(session: Session, org_id: uuid.UUID, payload: dict[str, object]) -> None:
    """The eval job body (worker). Imported lazily: the eval runner pulls in the whole pipeline."""
    from app.evals.runner import run_eval

    run = EvalRepository(session, org_id).get(uuid.UUID(str(payload["eval_run_id"])))
    if run is None or run.status == "done":
        return
    run.status = "running"
    session.flush()
    limit = payload.get("limit")
    try:
        outcome = run_eval(run.dataset, run.pipeline, int(limit) if limit is not None else None)  # type: ignore[arg-type]
    except Exception as e:  # the run is marked failed with the reason; the job itself is finished
        run.status = "failed"
        run.error = str(e) or type(e).__name__
        run.finished_at = datetime.now(UTC)
        return
    run.metrics = outcome.metrics.model_dump()
    run.per_field = dict(outcome.per_field)
    run.documents = outcome.documents
    run.status = "done"
    run.finished_at = datetime.now(UTC)


def corrections_summary(session: Session, ctx: OrgContext) -> api.CorrectionsSummary:
    fields, documents = ReviewRepository(session, ctx.org_id).corrections_count()
    return api.CorrectionsSummary(fields=fields, documents=documents)

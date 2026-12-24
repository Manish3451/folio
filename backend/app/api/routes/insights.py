"""Measuring: the pipeline board, analytics, and eval runs."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import Admin, OrgDB, Viewer, get_platform, get_settings
from app.core.config import Settings
from app.schemas import api
from app.services import analytics, evals
from app.services.platform import Platform

router = APIRouter(tags=["insights"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/pipeline", response_model=api.PipelineView)
def pipeline(ctx: Viewer, db: OrgDB, settings: SettingsDep) -> api.PipelineView:
    return analytics.pipeline_view(db, ctx, settings)


@router.get("/analytics", response_model=api.Analytics)
def get_analytics(ctx: Viewer, db: OrgDB, days: Annotated[int, Query(ge=1, le=90)] = 14) -> api.Analytics:
    return analytics.analytics(db, ctx, days)


@router.get("/evals", response_model=list[api.EvalRunOut])
def list_evals(ctx: Viewer, db: OrgDB) -> list[api.EvalRunOut]:
    return evals.list_runs(db, ctx)


@router.get("/evals/corrections", response_model=api.CorrectionsSummary)
def corrections(ctx: Viewer, db: OrgDB) -> api.CorrectionsSummary:
    return evals.corrections_summary(db, ctx)


@router.post("/evals/run", response_model=api.EvalRunOut, status_code=202)
def run_eval(
    body: api.EvalRunRequest,
    ctx: Admin,
    db: OrgDB,
    settings: SettingsDep,
    platform: Annotated[Platform, Depends(get_platform)],
) -> api.EvalRunOut:
    out, job_id = evals.start_run(db, ctx, settings, body)
    db.commit()
    platform.dispatcher.notify(job_id)
    return out


@router.get("/evals/{run_id}", response_model=api.EvalRunOut)
def get_eval(run_id: uuid.UUID, ctx: Viewer, db: OrgDB) -> api.EvalRunOut:
    return evals.get_run(db, ctx, run_id)

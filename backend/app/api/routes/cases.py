"""Cases: a group of documents checked against each other (e.g. one insurance claim)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile

from app.api.deps import OrgDB, Reviewer, Viewer, get_platform
from app.api.routes.documents import accept_upload
from app.schemas import api
from app.services import cases
from app.services.platform import Platform

router = APIRouter(tags=["cases"])
PlatformDep = Annotated[Platform, Depends(get_platform)]


@router.post("/cases", response_model=api.CaseSummary, status_code=201)
def create_case(body: api.CaseCreate, ctx: Reviewer, db: OrgDB) -> api.CaseSummary:
    return cases.create_case(db, ctx, body)


@router.get("/cases", response_model=list[api.CaseSummary])
def list_cases(ctx: Viewer, db: OrgDB) -> list[api.CaseSummary]:
    return cases.list_cases(db, ctx)


@router.get("/cases/{case_id}", response_model=api.CaseDetail)
def get_case(case_id: uuid.UUID, ctx: Viewer, db: OrgDB) -> api.CaseDetail:
    return cases.case_detail(db, ctx.org_id, case_id)


@router.post("/cases/{case_id}/documents", response_model=api.UploadAccepted, status_code=202)
def add_document(
    case_id: uuid.UUID,
    ctx: Reviewer,
    db: OrgDB,
    platform: PlatformDep,
    file: Annotated[UploadFile, File()],
    pipeline: Annotated[api.PipelineName | None, Form()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
) -> api.UploadAccepted:
    cases.get_case(db, ctx.org_id, case_id)
    return accept_upload(db, ctx, platform, file, case_id, pipeline, idempotency_key)


@router.post("/cases/{case_id}/checks", response_model=api.CaseDetail)
def run_checks(case_id: uuid.UUID, ctx: Reviewer, db: OrgDB, platform: PlatformDep) -> api.CaseDetail:
    """Run the cross-document checks again now (e.g. after a rule change)."""
    job_ids = cases.recheck(db, ctx.org_id, case_id)
    db.commit()
    for job_id in job_ids:
        platform.dispatcher.notify(job_id)
    return cases.case_detail(db, ctx.org_id, case_id)

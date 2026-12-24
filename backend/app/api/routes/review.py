"""The review queue: list, open one, decide (approve / correct / reject), assign."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import OrgDB, Reviewer, Viewer, get_platform
from app.schemas import api
from app.services import review
from app.services.platform import Platform

router = APIRouter(tags=["review"])
PlatformDep = Annotated[Platform, Depends(get_platform)]


@router.get("/review", response_model=api.ReviewPage)
def list_items(
    ctx: Viewer,
    db: OrgDB,
    reason: Annotated[str | None, Query(max_length=40)] = None,
    status: Literal["open", "approved", "corrected", "rejected", "all"] = "open",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> api.ReviewPage:
    return review.list_items(db, ctx, None if status == "all" else status, reason, cursor, limit)


@router.get("/review/{item_id}", response_model=api.ReviewItemDetail)
def get_item(item_id: uuid.UUID, ctx: Viewer, db: OrgDB, platform: PlatformDep) -> api.ReviewItemDetail:
    return review.detail(db, ctx, platform, item_id)


@router.post("/review/{item_id}", response_model=api.ReviewItemOut)
def decide(
    item_id: uuid.UUID, body: api.ReviewDecision, ctx: Reviewer, db: OrgDB, platform: PlatformDep
) -> api.ReviewItemOut:
    out, job_ids = review.decide_item(db, ctx, item_id, body)
    db.commit()
    for job_id in job_ids:
        platform.dispatcher.notify(job_id)
    return out


@router.post("/review/{item_id}/assign", response_model=api.ReviewItemOut)
def assign(item_id: uuid.UUID, body: api.AssignRequest, ctx: Reviewer, db: OrgDB) -> api.ReviewItemOut:
    return review.assign(db, ctx, item_id, body)

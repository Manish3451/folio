"""Ask a question across documents; the answer cites page + quote."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import OrgDB, Reviewer, Viewer, get_settings
from app.core.config import Settings
from app.domain.search import Answer
from app.schemas import api
from app.services import ask

router = APIRouter(tags=["ask"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("/ask", response_model=Answer)
def ask_question(body: api.AskRequest, ctx: Reviewer, db: OrgDB, settings: SettingsDep) -> Answer:
    return ask.ask(db, ctx, settings, body)


@router.get("/ask/modes", response_model=api.SearchModesOut)
def modes(ctx: Viewer, db: OrgDB, settings: SettingsDep) -> api.SearchModesOut:
    return ask.modes(db, ctx, settings)

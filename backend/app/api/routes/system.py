"""Open routes: health, the browser's auth config, and signed file links (local storage)."""

from __future__ import annotations

import mimetypes
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text

from app.api.deps import get_platform, get_settings
from app.core.config import Settings
from app.db.session import system_session
from app.schemas import api
from app.services.errors import NotFound
from app.services.platform import Platform
from app.storage import InvalidToken, LocalDiskStorage

router = APIRouter(tags=["system"])
VERSION = "0.1.0"


@router.get("/health", response_model=api.Health)
def health(settings: Annotated[Settings, Depends(get_settings)]) -> api.Health:
    """Liveness + "can we reach the database". degraded (still 200) so a load balancer can tell them apart."""
    try:
        with system_session() as s:
            s.execute(text("select 1"))
        db_ok = True
    except Exception:  # any DB error means "degraded", never a 500 from the health check itself
        db_ok = False
    return api.Health(
        status="ok" if db_ok else "degraded",
        version=VERSION,
        database=db_ok,
        worker_mode=settings.worker_mode,
        auth_mode=settings.auth_mode,
    )


@router.get("/auth/config", response_model=api.AuthConfig)
def auth_config(settings: Annotated[Settings, Depends(get_settings)]) -> api.AuthConfig:
    """What the browser needs to start a sign-in. The anon key is public by design; no secret is sent."""
    if settings.auth_mode == "supabase":
        return api.AuthConfig(
            mode="supabase",
            supabase_url=settings.supabase_url.rstrip("/"),
            supabase_anon_key=settings.supabase_anon_key,
        )
    return api.AuthConfig(mode="dev")


@router.get("/files/{token}", response_class=Response, responses={200: {"content": {"application/octet-stream": {}}}})
def signed_file(token: str, platform: Annotated[Platform, Depends(get_platform)]) -> Response:
    """Serve a file from local storage when the signed token is valid and not expired."""
    storage = platform.storage
    if not isinstance(storage, LocalDiskStorage):
        raise NotFound("file links are served by the storage provider")
    try:
        path = storage.resolve_token(token)
        data = storage.get(path)
    except (InvalidToken, FileNotFoundError, ValueError) as e:
        raise NotFound("link expired or invalid") from e
    media = mimetypes.guess_type(path)[0] or "application/octet-stream"
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=300"})

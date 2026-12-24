"""The FastAPI app: /v1 API, OpenAPI docs at /v1/docs, and the built frontend with SPA fallback.
(/docs belongs to the frontend: it is the public docs page.)

    create_app()
      ├─ Platform (settings, storage, dispatcher) + auth adapter, kept on app.state
      ├─ lifespan: WORKER_MODE=inline starts the worker thread (and stops it on shutdown)
      ├─ /v1/...   every router in app/api/routes
      ├─ errors    every error is {"detail": "<one sentence>"} with the right status code
      └─ /...      backend/static (the React build); unknown paths get index.html so the
                   browser router can handle /app/documents/123 on a page reload

Run:  uv run uvicorn app.main:app --port 8040
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import ROUTERS
from app.api.routes.system import VERSION
from app.auth import AuthError, make_auth
from app.core.config import Settings, get_settings
from app.repositories.base import BadCursor
from app.services.errors import ServiceError
from app.services.platform import Platform
from app.storage import make_storage
from app.worker.dispatch import InlineDispatcher, make_dispatcher
from app.worker.runner import start_inline

log = logging.getLogger(__name__)


def _validation_detail(exc: RequestValidationError) -> str:
    """FastAPI's list of errors as one readable sentence, e.g. "body.name: String should have at least 2 characters"."""
    parts = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err.get("loc", ()) if p != "body") or "request"
        parts.append(f"{where}: {err.get('msg', 'invalid')}")
    return "; ".join(parts) or "invalid request"


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ServiceError)
    async def service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(AuthError)
    async def auth_error(_: Request, exc: AuthError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=headers)

    @app.exception_handler(BadCursor)
    async def bad_cursor(_: Request, exc: BadCursor) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": _validation_detail(exc)}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse({"detail": "internal error, the team has been told"}, status_code=500)


def _add_frontend(app: FastAPI, static_dir: Path) -> None:
    index = static_dir / "index.html"
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def frontend(path: str) -> FileResponse | JSONResponse:
        if path == "v1" or path.startswith("v1/"):
            return JSONResponse({"detail": "not found"}, status_code=404)
        if not index.exists():
            return JSONResponse(
                {
                    "detail": "Folio API is running. The frontend is not built: see /docs for the API, "
                    "or run `npm run build` in frontend/ (it writes backend/static)."
                },
                status_code=200 if path == "" else 404,
            )
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(settings: Settings | None = None, platform: Platform | None = None) -> FastAPI:
    settings = settings or get_settings()
    platform = platform or Platform(
        settings=settings, storage=make_storage(settings), dispatcher=make_dispatcher(settings)
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        worker = None
        if settings.worker_mode == "inline" and isinstance(platform.dispatcher, InlineDispatcher):
            worker = start_inline(platform)
        try:
            yield
        finally:
            if worker is not None:
                thread, stop = worker
                stop.set()
                platform.dispatcher.wake.set()  # type: ignore[attr-defined]
                thread.join(timeout=10)

    app = FastAPI(
        title="Folio API",
        version=VERSION,
        description="Document intelligence with proof for every value. Auth: `Authorization: Bearer <token or "
        "fol_live_ key>` (dev mode: `X-Dev-User: you@example.com`); pick an org with `X-Org-Id`.",
        lifespan=lifespan,
        docs_url="/v1/docs",
        redoc_url=None,
        openapi_url="/v1/openapi.json",
    )
    app.state.platform = platform
    app.state.auth = make_auth(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    _add_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router, prefix="/v1")
    _add_frontend(app, settings.static_dir)
    return app


app = create_app()

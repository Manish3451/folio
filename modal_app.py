"""Folio on Modal: one app, three functions, CPU only.

    browser / API client
          │ HTTPS
          ▼
    web (ASGI, FastAPI + built React UI)  ── POST /v1/documents ──▶ row + job in Postgres, then .spawn() ─┐
          │                                                                                              │
          │ SQL (DATABASE_URL, Supabase Postgres + pgvector)                                             ▼
          ├──────────────────────────────────────────────────────────────────────────▶ process_job (worker)
          │                                                                           read ▸ classify ▸ extract
          │                                                                           ▸ verify ▸ index ▸ finalize
    sweep (every 2 min): picks up any job whose spawn was lost or whose worker died (the jobs table is the truth)

Files: Supabase Storage when STORAGE_BACKEND=supabase is in the secret (recommended), else the Modal volume
"folio-data" mounted at /data (the web commits it after an upload, the worker reloads it before reading).

Deploy (from the repo root, after review):
    cd frontend && npm ci && npm run build && cd ..      # writes backend/static
    modal secret create folio-app DATABASE_URL=... SUPABASE_URL=... SUPABASE_ANON_KEY=... \
        SUPABASE_SERVICE_KEY=... SIGNING_SECRET=... [SUPABASE_JWT_SECRET=...] [STORAGE_BACKEND=supabase]
    modal run modal_app.py::migrate                      # alembic upgrade head on the Supabase database
    modal deploy modal_app.py
Safe by default: no LLM key is set here, so nothing on the public URL can spend money (free OCR + rules + keyword
and local-embedding search). See docs/DEPLOY.md.
"""

from __future__ import annotations

import time
from pathlib import Path

import modal

HERE = Path(__file__).parent
BACKEND = HERE / "backend"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"

app = modal.App("folio")
data = modal.Volume.from_name("folio-data", create_if_missing=True)
secret = modal.Secret.from_name("folio-app")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("uv==0.12.22")
    # The backend's libraries, exactly the versions in uv.lock (no dev tools).
    .add_local_file(BACKEND / "pyproject.toml", "/app/pyproject.toml", copy=True)
    .add_local_file(BACKEND / "uv.lock", "/app/uv.lock", copy=True)
    .run_commands(
        "cd /app && uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt"
        " && uv pip install --system -r requirements.txt"
    )
    # Bake the free embedding model into the image so a cold start does not download it.
    .run_commands(
        f"python -c \"from fastembed import TextEmbedding; TextEmbedding('{EMBEDDING_MODEL}', cache_dir='/models')\""
    )
    .env(
        {
            "ENV": "prod",
            "AUTH_MODE": "supabase",
            "WORKER_MODE": "modal",
            "STORAGE_DIR": "/data/files",
            "MODEL_CACHE_DIR": "/models",
            "EMBEDDING_PROVIDER": "local",
            "LLM_PROVIDER": "off",
            "VLM_PROVIDER": "off",
            "LLM_MAX_COST_USD": "0",
            "PYTHONUNBUFFERED": "1",
        }
    )
    # Code and UI last: changing them rebuilds only these thin layers.
    .add_local_dir(BACKEND / "app", "/app/app", ignore=["**/__pycache__"])
    .add_local_dir(BACKEND / "migrations", "/app/migrations", ignore=["**/__pycache__"])
    .add_local_file(BACKEND / "alembic.ini", "/app/alembic.ini")
    .add_local_dir(BACKEND / "static", "/app/static")
)


def _enter_app_dir() -> None:
    import os
    import sys

    sys.path.insert(0, "/app")
    os.chdir("/app")


class _VolumeSync:
    """ASGI wrapper for the volume fallback: commit after uploads (so the worker sees the file) and reload
    before serving stored files (so the web sees page images the worker wrote). Not needed with Supabase Storage."""

    UPLOAD_SUFFIX = "/documents"

    def __init__(self, inner, volume: modal.Volume) -> None:
        self.inner, self.volume, self._last_reload = inner, volume, 0.0

    async def __call__(self, scope, receive, send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if path.startswith("/v1/files/") and time.monotonic() - self._last_reload > 2:
            self.volume.reload()
            self._last_reload = time.monotonic()
        await self.inner(scope, receive, send)
        if scope["type"] == "http" and scope.get("method") == "POST" and path.endswith(self.UPLOAD_SUFFIX):
            self.volume.commit()


@app.function(
    image=image,
    secrets=[secret],
    volumes={"/data": data},
    cpu=1.0,
    memory=2048,
    scaledown_window=300,  # 5 min awake after use, then it sleeps and costs nothing
    min_containers=0,
    timeout=600,
)
@modal.concurrent(max_inputs=20)
@modal.asgi_app(label="folio")
def web():
    _enter_app_dir()
    from app.core.config import get_settings
    from app.main import create_app

    fastapi_app = create_app()
    return fastapi_app if get_settings().storage_backend == "supabase" else _VolumeSync(fastapi_app, data)


@app.function(image=image, secrets=[secret], volumes={"/data": data}, cpu=2.0, memory=4096, timeout=900)
def process_job(job_id: str) -> None:
    """One document through the pipeline. Safe to run twice: the runner claims the job row first."""
    import uuid

    _enter_app_dir()
    from app.worker.runner import process_job as run

    data.reload()
    run(uuid.UUID(job_id))
    data.commit()


@app.function(
    image=image,
    secrets=[secret],
    volumes={"/data": data},
    cpu=2.0,
    memory=4096,
    timeout=900,
    schedule=modal.Period(minutes=2),
)
def sweep() -> int:
    """Runs jobs that are due (retries with backoff) or stuck (a worker died mid-job)."""
    _enter_app_dir()
    from app.worker.runner import sweep as run_sweep

    data.reload()
    done = run_sweep()
    data.commit()
    return done


@app.function(image=image, secrets=[secret], timeout=300)
def migrate() -> None:
    """Bring the database schema up to date: `modal run modal_app.py::migrate`."""
    import subprocess

    _enter_app_dir()
    subprocess.run(["alembic", "upgrade", "head"], check=True, cwd="/app")

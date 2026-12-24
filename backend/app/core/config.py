"""All settings in one place, read from the environment (and backend/.env when present).

Why one Settings object: every module asks the same place, tests can build their own Settings,
and the defaults are the SAFE ones (dev auth only on localhost, every paid provider off).

    env var / .env ──▶ Settings ──▶ get_settings() (cached) ──▶ FastAPI deps, worker, CLI
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # --- runtime ---
    env: Literal["dev", "test", "prod"] = "dev"
    public_url: str = "http://localhost:8040"
    database_url: str = "postgresql+psycopg://folio:folio@127.0.0.1:55433/folio"
    # The role the API and worker switch to inside every transaction, so Row Level Security applies
    # even when the connecting user owns the tables. Created by the first migration.
    db_app_role: str = "folio_app"

    # --- auth ---
    # dev: no password, the browser sends X-Dev-User (refused when env=prod).
    # supabase: Supabase access tokens (ES256 via JWKS, or HS256 with SUPABASE_JWT_SECRET).
    auth_mode: Literal["dev", "supabase"] = "dev"
    supabase_url: str = ""
    supabase_anon_key: str = ""  # public by design, sent to the browser
    supabase_jwt_secret: str = ""  # only for older HS256 projects
    supabase_service_key: str = ""  # server only: Storage uploads
    allowed_emails: str = ""  # comma separated; empty = anyone who signs up may create an org

    # --- storage ---
    storage_backend: Literal["local", "supabase"] = "local"
    storage_dir: Path = BACKEND_DIR / "data" / "files"
    supabase_bucket: str = "folio"
    signing_secret: str = "dev-only-change-me"  # signs short-lived local file URLs
    max_upload_mb: int = 50

    # --- worker ---
    # inline: a thread inside the API process polls the jobs table (local, tests, single container).
    # modal: the API spawns the Modal worker function; a cron sweep picks up anything missed.
    worker_mode: Literal["inline", "modal", "off"] = "inline"
    worker_poll_seconds: float = 1.0
    job_max_attempts: int = 3
    duplicate_window_hours: int = 24

    # --- document AI providers (all paid ones OFF unless a key is set AND enabled) ---
    ocr_engine: Literal["rapidocr", "off"] = "rapidocr"
    llm_provider: Literal["off", "openrouter", "openai"] = "off"
    llm_api_key: str = ""
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "openai/gpt-4o-mini"
    vlm_provider: Literal["off", "openrouter", "openai"] = "off"
    vlm_model: str = "openai/gpt-4o-mini"
    llm_max_cost_usd: float = 0.0  # hard cap per process; 0 = no paid call can run

    # --- search ---
    # local: fastembed (free, runs on CPU, downloads a small model once). off: keyword search only.
    embedding_provider: Literal["off", "local", "openai"] = "local"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_api_key: str = ""
    rerank_provider: Literal["off", "local"] = "off"
    model_cache_dir: Path = BACKEND_DIR / "data" / "models"

    # --- misc ---
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5190"])
    static_dir: Path = BACKEND_DIR / "static"

    @property
    def paid_llm_on(self) -> bool:
        return self.llm_provider != "off" and bool(self.llm_api_key) and self.llm_max_cost_usd > 0

    @property
    def paid_vlm_on(self) -> bool:
        return self.vlm_provider != "off" and bool(self.llm_api_key) and self.llm_max_cost_usd > 0


EMBEDDING_DIM = 384  # bge-small-en-v1.5; paid adapters must ask for this size too (chunks.embedding column)


@lru_cache
def get_settings() -> Settings:
    return Settings()

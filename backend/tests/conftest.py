"""Shared test setup.

Unit tests (docai, verify, chunking) need nothing. Tests that touch the database use the `db_url`
fixture (or anything built on it), which migrates the local test database once per run:

    docker run -d --name folio-pg -e POSTGRES_USER=folio -e POSTGRES_PASSWORD=folio -e POSTGRES_DB=folio \\
        -p 127.0.0.1:55433:5432 pgvector/pgvector:pg16
    docker exec folio-pg psql -U folio -c "create database folio_test"

Settings are pointed at the test database BEFORE any app module reads them.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Iterator

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://folio:folio@127.0.0.1:55433/folio_test")
os.environ.update(
    {
        "ENV": "test",
        "DATABASE_URL": TEST_DATABASE_URL,
        "AUTH_MODE": "dev",
        "WORKER_MODE": "off",
        "STORAGE_BACKEND": "local",
        "STORAGE_DIR": tempfile.mkdtemp(prefix="folio-test-files-"),
        "EMBEDDING_PROVIDER": "off",
        "RERANK_PROVIDER": "off",
        "LLM_PROVIDER": "off",
        "VLM_PROVIDER": "off",
        "LLM_API_KEY": "",
        "LLM_MAX_COST_USD": "0",
    }
)


@pytest.fixture(scope="session")
def db_url() -> str:
    """Migrate the test database to head once, then hand out its URL."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    try:
        with create_engine(TEST_DATABASE_URL).connect() as conn:
            conn.execute(text("select 1"))
    except Exception as e:  # pragma: no cover - only when Postgres is down
        pytest.skip(f"test database not reachable ({e}); start folio-pg, see tests/conftest.py")
    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={TEST_DATABASE_URL}"]})()
    command.upgrade(cfg, "head")
    return TEST_DATABASE_URL


@pytest.fixture()
def clean_db(db_url: str) -> Iterator[str]:
    """Empty every table before the test (tests stay independent)."""
    from sqlalchemy import text

    from app.db.models import Base
    from app.db.session import get_engine

    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield db_url


@pytest.fixture()
def org_id(clean_db: str) -> uuid.UUID:
    """One empty org (no schemas or rules seeded)."""
    from app.db.models import Org
    from app.db.session import system_session

    oid = uuid.uuid4()
    with system_session() as s:
        s.add(Org(id=oid, name="Test Org", settings={}))
    return oid

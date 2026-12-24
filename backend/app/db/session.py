"""Database connections, and the one place Row Level Security is switched on for a transaction.

    org_session(org_id)
      BEGIN
      SET LOCAL ROLE folio_app                       ← a role that does NOT bypass RLS
      SELECT set_config('app.org_id', '<org>', true) ← the policies compare every row's org_id to this
      ... queries ...                                 ← Postgres itself hides other orgs' rows
      COMMIT

`system_session()` skips both: only for work that is not about one org (claiming jobs from the queue,
looking up which orgs a user belongs to, checking an API key). Keep its use rare and obvious.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    return create_engine(url or get_settings().database_url, pool_pre_ping=True, pool_size=5, max_overflow=10)


@lru_cache
def _factory(url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


def scope_to_org(session: Session, org_id: uuid.UUID) -> None:
    """Switch the current transaction to the RLS role and set the org the policies check."""
    role = get_settings().db_app_role
    session.execute(text(f'SET LOCAL ROLE "{role}"'))
    session.execute(text("SELECT set_config('app.org_id', :org, true)"), {"org": str(org_id)})


@contextmanager
def org_session(org_id: uuid.UUID, url: str | None = None) -> Iterator[Session]:
    """A transaction that can only see and write rows of one org. Commits on success, rolls back on error."""
    session = _factory(url)()
    try:
        scope_to_org(session, org_id)
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def system_session(url: str | None = None) -> Iterator[Session]:
    """A transaction without the org lock (see module docstring for when this is allowed)."""
    session = _factory(url)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

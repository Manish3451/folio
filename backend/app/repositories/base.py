"""Shared bits for repositories: the org-bound base class, cursor pagination, and keeping RLS on after a commit.

Why repositories: every query lives in one small class per aggregate and ALWAYS filters by org_id.
Row Level Security is the second lock; this is the first. Services never write raw queries.

Cursor pagination (why not ?page=3): rows keep arriving, so "page 3" shifts under you. A cursor says
"continue after this row" and stays correct. Ours is opaque base64 of (created_at, id):

    newest ──▶ … ──▶ row(created_at=T, id=X) │ next page starts strictly after (T, X)
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime

from sqlalchemy import Connection, event, text
from sqlalchemy.orm import Session, SessionTransaction

from app.core.config import get_settings


class BadCursor(ValueError):
    """The cursor was not made by us (or is from an older format)."""


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{row_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        stamp, _, row_id = raw.partition("|")
        return datetime.fromisoformat(stamp), uuid.UUID(row_id)
    except (ValueError, UnicodeDecodeError) as e:
        raise BadCursor("invalid cursor") from e


def keep_org_scope(session: Session, org_id: uuid.UUID) -> None:
    """Re-apply the RLS role and org id at the start of every LATER transaction of this session.

    org_session() scopes the first transaction only (SET LOCAL ends at COMMIT). A request that commits
    halfway (upload: commit the row, then wake the worker) would otherwise continue unlocked.
    """
    role = get_settings().db_app_role

    def _scope(_session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
        connection.execute(text(f'SET LOCAL ROLE "{role}"'))
        connection.execute(text("SELECT set_config('app.org_id', :org, true)"), {"org": str(org_id)})

    event.listen(session, "after_begin", _scope)


class OrgRepository:
    """Base for every org-scoped repository: holds the session and the org every query filters on."""

    def __init__(self, session: Session, org_id: uuid.UUID) -> None:
        self.session = session
        self.org_id = org_id

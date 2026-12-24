"""The audit trail: one Event row per thing that happened, with a sentence a person can read.

    record(session, org, "review.corrected", "total changed from 2952.00 to 2592.00", document_id=...)

The pipeline view and the document timeline are just these rows in order.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Event


def record(
    session: Session,
    org_id: uuid.UUID,
    kind: str,
    message: str,
    *,
    document_id: uuid.UUID | None = None,
    case_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    data: dict[str, Any] | None = None,
    duration_ms: int | None = None,
) -> Event:
    event = Event(
        org_id=org_id,
        kind=kind,
        message=message,
        document_id=document_id,
        case_id=case_id,
        actor_id=actor_id,
        data=data or {},
        duration_ms=duration_ms,
        # The wall clock, not Postgres now(): now() is when the TRANSACTION began, so a long stage's event
        # would sort before the per-page events written while it ran.
        created_at=datetime.now(UTC),
    )
    session.add(event)
    session.flush()
    return event

"""The jobs table as a queue (no Redis, no broker: Postgres is already there and is transactional).

Claiming a job, safely with many workers:

    SELECT ... FROM jobs
     WHERE (status='queued' AND run_after <= now())          -- due
        OR (status='running' AND locked_at < now() - 10 min)  -- a worker died holding it: take it back
     ORDER BY run_after
     LIMIT 1
     FOR UPDATE SKIP LOCKED      ◀── two workers never get the same row; neither waits for the other

Failures retry with exponential backoff (15 s, 30 s, 60 s, ...) until JOB_MAX_ATTEMPTS, then the job fails.
These run in a SYSTEM session: the queue spans all orgs. The work itself then runs in an org session.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import Job

STUCK_AFTER = timedelta(minutes=10)
BACKOFF_BASE_SECONDS = 15


@dataclass(frozen=True)
class ClaimedJob:
    """A snapshot of the claimed row, so the work runs without holding the claim transaction open."""

    id: uuid.UUID
    org_id: uuid.UUID
    kind: str
    document_id: uuid.UUID | None
    attempts: int
    payload: dict[str, Any] = field(default_factory=dict)


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=BACKOFF_BASE_SECONDS * 2 ** max(0, attempts - 1))


def claim(session: Session, job_id: uuid.UUID | None = None) -> ClaimedJob | None:
    now = datetime.now(UTC)
    due = or_(
        and_(Job.status == "queued", Job.run_after <= now),
        and_(Job.status == "running", Job.locked_at < now - STUCK_AFTER),
    )
    stmt = select(Job).where(due)
    if job_id is not None:
        stmt = stmt.where(Job.id == job_id)
    job = session.scalar(stmt.order_by(Job.run_after).limit(1).with_for_update(skip_locked=True))
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_at = now
    job.started_at = job.started_at or now
    session.flush()
    return ClaimedJob(job.id, job.org_id, job.kind, job.document_id, job.attempts, dict(job.payload or {}))


def complete(session: Session, job_id: uuid.UUID) -> None:
    job = session.get(Job, job_id)
    if job is not None:
        job.status = "done"
        job.locked_at = None
        job.error = None
        job.finished_at = datetime.now(UTC)


def retry_or_fail(session: Session, job_id: uuid.UUID, error: str, max_attempts: int, *, permanent: bool) -> bool:
    """Schedule the next attempt, or give up. Returns True when the job is now failed for good."""
    job = session.get(Job, job_id)
    if job is None:
        return True
    job.error = error[:2000]
    job.locked_at = None
    if permanent or job.attempts >= max_attempts:
        job.status = "failed"
        job.finished_at = datetime.now(UTC)
        return True
    job.status = "queued"
    job.run_after = datetime.now(UTC) + backoff(job.attempts)
    return False

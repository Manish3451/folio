"""The jobs-table queue: SKIP LOCKED claims, backoff, max attempts, stuck-job reclaim, process_job twice."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.db.models import Document, Job
from app.db.session import system_session
from app.services.platform import Platform
from app.worker import queue
from app.worker.runner import process_job, sweep

pytestmark = pytest.mark.db


def _doc_and_job(org_id: uuid.UUID, **job: object) -> tuple[uuid.UUID, uuid.UUID]:
    doc_id, job_id = uuid.uuid4(), uuid.uuid4()
    with system_session() as s:
        s.add(
            Document(
                id=doc_id,
                org_id=org_id,
                filename="a.pdf",
                mime="application/pdf",
                bytes=1,
                sha256="0" * 64,
                storage_path="orgs/x/a.pdf",
                status="queued",
                review_reasons=[],
                cost_usd=0.0,
            )
        )
        s.flush()
        s.add(Job(id=job_id, org_id=org_id, document_id=doc_id, kind="process", payload={"run": "r1"}, **job))
    return doc_id, job_id


def _job(job_id: uuid.UUID) -> Job:
    with system_session() as s:
        job = s.get(Job, job_id)
        assert job is not None
        return job


def test_two_workers_never_claim_the_same_job(org_id: uuid.UUID) -> None:
    _doc_and_job(org_id)
    with system_session() as first, system_session() as second:
        a = queue.claim(first)
        b = queue.claim(second)  # the row is locked by the first transaction: skipped, not waited on
        assert a is not None and b is None


def test_failure_backs_off_then_fails_the_document_readably(
    org_id: uuid.UUID, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc_id, job_id = _doc_and_job(org_id)

    def boom(*args: object) -> None:
        raise ConnectionError("storage timed out")

    monkeypatch.setattr("app.worker.runner.run_document", boom)
    process_job(job_id, platform)
    job = _job(job_id)
    assert job.status == "queued" and job.attempts == 1 and "storage timed out" in (job.error or "")
    wait = job.run_after - datetime.now(UTC)
    assert timedelta(seconds=queue.BACKOFF_BASE_SECONDS - 2) < wait <= timedelta(seconds=queue.BACKOFF_BASE_SECONDS)
    assert sweep(platform=platform) == 0  # not due yet

    for attempt in range(2, platform.settings.job_max_attempts + 1):
        with system_session() as s:
            s.get(Job, job_id).run_after = datetime.now(UTC) - timedelta(seconds=1)  # type: ignore[union-attr]
        process_job(job_id, platform)
        assert _job(job_id).attempts == attempt
    job = _job(job_id)
    assert job.status == "failed"
    with system_session() as s:
        doc = s.get(Document, doc_id)
        assert doc is not None and doc.status == "failed"
        assert doc.error == "processing failed after 3 attempts: ConnectionError: storage timed out"


def test_backoff_doubles() -> None:
    assert [queue.backoff(n).total_seconds() for n in (1, 2, 3)] == [15, 30, 60]


def test_stuck_running_job_is_reclaimed(org_id: uuid.UUID) -> None:
    long_ago = datetime.now(UTC) - timedelta(minutes=30)
    _, stuck = _doc_and_job(org_id, status="running", attempts=1, locked_at=long_ago)
    _, fresh = _doc_and_job(org_id, status="running", attempts=1, locked_at=datetime.now(UTC))
    with system_session() as s:
        claimed = queue.claim(s)
    assert claimed is not None and claimed.id == stuck and claimed.attempts == 2
    with system_session() as s:
        assert queue.claim(s) is None  # the fresh one is still owned by a live worker
    assert _job(fresh).status == "running"


def test_process_job_twice_is_safe(org_id: uuid.UUID, platform: Platform, monkeypatch: pytest.MonkeyPatch) -> None:
    _, job_id = _doc_and_job(org_id)
    calls: list[uuid.UUID] = []
    monkeypatch.setattr("app.worker.runner.run_document", lambda p, o, d, payload: calls.append(d))
    process_job(job_id, platform)
    process_job(job_id, platform)
    assert len(calls) == 1 and _job(job_id).status == "done"


def test_process_job_for_a_missing_id_does_nothing(platform: Platform, clean_db: str) -> None:
    process_job(uuid.uuid4(), platform)  # e.g. the document (and its job) was deleted before the worker ran

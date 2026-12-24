"""End to end through the API and the worker, on generated SYNTHETIC text PDFs (SCOPE done-means 1-3).

upload ─▶ 202 queued ─▶ run_jobs() ─▶ GET /v1/documents/{id}: done | needs_review | failed
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Event, Job
from app.db.session import system_session
from app.pipeline import stages
from app.services.platform import Platform
from tests.api.support import as_user, create_org, invoice_pdf, run_jobs, upload

pytestmark = pytest.mark.db

ANA = "ana@example.com"


def test_clean_invoice_reaches_done_with_fields_evidence_and_checks(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    started = time.perf_counter()
    r = upload(client, h, invoice_pdf(), key="kos-20431")
    assert time.perf_counter() - started < 1.0
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "queued" and not body["duplicate"] and not body["idempotent_replay"]
    doc_id = body["document_id"]
    assert platform.dispatcher.notified  # the worker was told

    assert run_jobs(platform) >= 1
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "done", doc["review_reasons"]
    assert doc["doc_type"] == "invoice" and doc["page_count"] == 1 and doc["strategies"] == ["text"]
    ext = doc["extraction"]
    assert ext["valid"] is True and ext["data"]["total"] == 2592.0 and ext["data"]["invoice_number"] == "KOS-20431"
    total = next(f for f in ext["fields"] if f["path"] == "total")
    assert total["page"] == 1 and total["box"] is not None and "2,592.00" in total["quote"]
    names = {c["name"]: c["status"] for c in ext["checks"]}
    assert names["arithmetic.total"] == "pass" and names["evidence.quote"] == "pass"
    assert doc["checks_passed"] == doc["checks_total"] > 0
    assert doc["review_item_id"] is None

    page = client.get(f"/v1/documents/{doc_id}/pages/1", headers=h).json()
    assert page["strategy"] == "text" and page["lines"] and page["image_url"]
    png = client.get(page["image_url"].replace(platform.settings.public_url, ""))
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    original = client.get(doc["original_url"].replace(platform.settings.public_url, ""))
    assert original.content[:4] == b"%PDF"

    kinds = [e["kind"] for e in client.get(f"/v1/documents/{doc_id}/events", headers=h).json()]
    assert kinds[0] == "stored"
    for kind in ("page.read", "read", "classified", "extracted", "verified", "indexed", "finished"):
        assert kind in kinds
    events = client.get(f"/v1/documents/{doc_id}/events", headers=h).json()
    assert all(e["duration_ms"] is not None for e in events if e["kind"] in ("read", "extracted", "finished"))
    assert "run" not in events[-1]["data"]

    usage = client.get("/v1/org/usage", headers=h).json()
    assert usage["pages"] == 1 and usage["documents"] == 1

    exported = client.get(f"/v1/documents/{doc_id}/json", headers=h)
    assert "attachment" in exported.headers["content-disposition"]
    assert exported.json()["data"]["total"] == 2592.0 and exported.json()["evidence"]


def test_wrong_total_lands_in_review_with_arithmetic_reason(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf(total="2,952.00", number="KOS-1")).json()["document_id"]
    run_jobs(platform)
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "needs_review"
    assert "arithmetic" in doc["review_reasons"]
    assert doc["review_item_id"] is not None
    failed = [c for c in doc["extraction"]["checks"] if c["status"] == "fail"]
    assert any(c["name"] == "arithmetic.total" for c in failed)
    total = next(f for f in doc["extraction"]["fields"] if f["path"] == "total")
    assert "arithmetic.total" in total["checks"]  # the viewer links the failed check to the field
    queue = client.get("/v1/review?reason=arithmetic", headers=h).json()
    assert queue["counts"]["all"] == 1 and queue["counts"]["by_reason"]["arithmetic"] == 1
    assert queue["items"][0]["document_id"] == doc_id
    assert "Kestrel" in queue["items"][0]["subtitle"]


def test_password_protected_pdf_fails_with_readable_error(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf(password="secret")).json()["document_id"]
    run_jobs(platform)
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "failed"
    assert doc["error"] == "file is password protected"
    with system_session() as s:
        job = s.scalar(select(Job).where(Job.document_id == doc_id))
        assert job is not None and job.status == "failed" and job.attempts == 1  # no pointless retries


def test_retry_after_a_crash_skips_finished_stages(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf()).json()["document_id"]

    def crash(*args: object, **kwargs: object) -> None:
        raise RuntimeError("worker lost its connection")

    monkeypatch.setattr(stages, "index_document", crash)
    monkeypatch.setattr(stages.IndexStage, "run", lambda self, s, run: crash())
    run_jobs(platform)
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "verifying"  # stopped in the index stage, will retry
    with system_session() as s:
        job = s.scalar(select(Job).where(Job.document_id == doc_id))
        assert job is not None and job.status == "queued" and job.attempts == 1 and "lost its connection" in job.error
        job.run_after = job.created_at  # due now instead of after the backoff

    monkeypatch.undo()
    calls = {"read": 0}
    real_read = stages.read_document

    def counting_read(*args: object, **kwargs: object) -> object:
        calls["read"] += 1
        return real_read(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(stages, "read_document", counting_read)
    run_jobs(platform)
    assert calls["read"] == 0  # the saved pages were reused
    assert client.get(f"/v1/documents/{doc_id}", headers=h).json()["status"] == "done"
    with system_session() as s:
        kinds = s.scalars(select(Event.kind).where(Event.document_id == doc_id)).all()
    assert kinds.count("read") == 1 and kinds.count("extracted") == 1 and kinds.count("finished") == 1


def test_reprocess_reuses_pages_and_makes_a_new_current_extraction(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf()).json()["document_id"]
    run_jobs(platform)
    first = client.get(f"/v1/documents/{doc_id}", headers=h).json()["extraction"]["id"]
    r = client.post(f"/v1/documents/{doc_id}/reprocess", json={}, headers=h)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    assert client.post(f"/v1/documents/{doc_id}/reprocess", json={}, headers=h).status_code == 409
    run_jobs(platform)
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "done" and doc["extraction"]["id"] != first
    kinds = [e["kind"] for e in client.get(f"/v1/documents/{doc_id}/events", headers=h).json()]
    assert kinds.count("read") == 1 and kinds.count("extracted") == 2
    assert client.get("/v1/org/usage", headers=h).json()["documents"] == 1


def test_same_invoice_number_again_is_flagged_duplicate(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    upload(client, h, invoice_pdf(), name="a.pdf")
    run_jobs(platform)
    # different bytes (another date), same vendor + invoice number
    second = upload(client, h, invoice_pdf(issue_date="2026-12-03"), name="b.pdf").json()
    assert second["duplicate"] is False
    run_jobs(platform)
    doc = client.get(f"/v1/documents/{second['document_id']}", headers=h).json()
    assert doc["status"] == "needs_review" and "duplicate" in doc["review_reasons"]

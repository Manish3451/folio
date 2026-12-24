"""API keys (hash only, last_used_at, role, revoke) and webhooks (signature, delivery, retries)."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.api_keys import hash_key
from app.db.models import ApiKey, Job, WebhookDelivery
from app.db.session import system_session
from app.services.platform import Platform
from app.services.webhooks import SIGNATURE_HEADER, verify_signature
from tests.api.support import as_user, create_org, invoice_pdf, run_jobs, upload

pytestmark = pytest.mark.db

ANA = "ana@example.com"


def test_api_key_lifecycle(client: TestClient) -> None:
    org_id = create_org(client, ANA)
    h = as_user(ANA)
    created = client.post("/v1/api-keys", json={"name": "ERP sync", "role": "reviewer"}, headers=h)
    assert created.status_code == 201
    key = created.json()["key"]
    assert key.startswith("fol_live_") and created.json()["display"].endswith(key[-4:])
    with system_session() as s:
        row = s.scalar(select(ApiKey))
        assert row is not None and row.key_hash == hash_key(key) and key not in row.key_hash
        assert row.last_used_at is None

    bearer = {"Authorization": f"Bearer {key}"}
    assert client.get("/v1/org", headers=bearer).json()["id"] == org_id
    r = upload(client, bearer, invoice_pdf())
    assert r.status_code == 202  # reviewer keys may upload
    assert client.get("/v1/api-keys", headers=bearer).status_code == 403  # but not manage keys
    assert client.get("/v1/me", headers=bearer).status_code == 403
    listed = client.get("/v1/api-keys", headers=h).json()
    assert listed[0]["last_used_at"] is not None and listed[0]["created_by"] == ANA and "key" not in listed[0]

    assert client.delete(f"/v1/api-keys/{listed[0]['id']}", headers=h).status_code == 204
    r = client.get("/v1/org", headers=bearer)
    assert r.status_code == 401 and "revoked" in r.json()["detail"]
    assert client.get("/v1/org", headers={"Authorization": "Bearer fol_live_madeup"}).status_code == 401


def _receiver(log: list[httpx.Request], status: int = 200) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        log.append(request)
        return httpx.Response(status)

    return httpx.MockTransport(handle)


def test_webhook_crud_and_signed_test_delivery(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    created = client.post(
        "/v1/webhooks", json={"url": "https://erp.example.com/hook", "events": ["document.done"]}, headers=h
    )
    assert created.status_code == 201
    hook = created.json()
    secret = hook["secret"]
    assert "secret" not in client.get("/v1/webhooks", headers=h).json()[0]

    seen: list[httpx.Request] = []
    platform.webhook_transport = _receiver(seen)
    delivery = client.post(f"/v1/webhooks/{hook['id']}/test", headers=h).json()
    assert delivery["status"] == "ok" and delivery["response_code"] == 200 and delivery["attempts"] == 1
    request = seen[0]
    assert verify_signature(secret, request.content, request.headers[SIGNATURE_HEADER])
    assert not verify_signature("whsec_wrong", request.content, request.headers[SIGNATURE_HEADER])
    assert json.loads(request.content)["event"] == "test"

    updated = client.patch(f"/v1/webhooks/{hook['id']}", json={"enabled": False}, headers=h).json()
    assert updated["enabled"] is False and updated["last_status"] == "ok"
    assert len(client.get(f"/v1/webhooks/{hook['id']}/deliveries", headers=h).json()) == 1
    assert client.delete(f"/v1/webhooks/{hook['id']}", headers=h).status_code == 204
    assert client.get(f"/v1/webhooks/{hook['id']}/deliveries", headers=h).status_code == 404


def test_document_done_webhook_is_delivered_by_the_worker(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    secret = client.post(
        "/v1/webhooks", json={"url": "https://erp.example.com/hook", "events": ["document.done"]}, headers=h
    ).json()["secret"]
    seen: list[httpx.Request] = []
    platform.webhook_transport = _receiver(seen)
    doc_id = upload(client, h, invoice_pdf()).json()["document_id"]
    run_jobs(platform)
    assert len(seen) == 1
    body = json.loads(seen[0].content)
    assert body["event"] == "document.done" and body["data"]["document_id"] == doc_id
    assert verify_signature(secret, seen[0].content, seen[0].headers[SIGNATURE_HEADER])


def test_failing_receiver_is_retried_with_backoff_then_failed(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    client.post("/v1/webhooks", json={"url": "https://down.example.com/hook", "events": ["document.done"]}, headers=h)
    seen: list[httpx.Request] = []
    platform.webhook_transport = _receiver(seen, status=503)
    upload(client, h, invoice_pdf())
    run_jobs(platform)
    with system_session() as s:
        job = s.scalar(select(Job).where(Job.kind == "webhook"))
        assert job is not None and job.status == "queued" and job.attempts == 1 and job.run_after > job.created_at
    for _ in range(platform.settings.job_max_attempts - 1):
        with system_session() as s:
            job = s.scalar(select(Job).where(Job.kind == "webhook"))
            job.run_after = job.created_at  # make the retry due now
        run_jobs(platform)
    assert len(seen) == platform.settings.job_max_attempts
    with system_session() as s:
        delivery = s.scalar(select(WebhookDelivery))
        assert delivery is not None and delivery.status == "failed" and delivery.response_code == 503
        assert delivery.attempts == platform.settings.job_max_attempts
        assert s.scalar(select(Job.status).where(Job.kind == "webhook")) == "done"

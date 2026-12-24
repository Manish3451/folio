"""Schemas (versioning), rules (CRUD, catalog, dry run), evals, analytics, pipeline board, ask."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Job
from app.db.session import system_session
from app.services.platform import Platform
from tests.api.support import as_user, create_org, invoice_pdf, run_jobs, upload

pytestmark = pytest.mark.db

ANA = "ana@example.com"

RECEIPT = {
    "doc_type": "delivery_note",
    "title": "Delivery note",
    "keywords": ["delivery note", "delivered"],
    "fields": [
        {"name": "note_number", "type": "text", "required": True, "labels": ["delivery note no"]},
        {"name": "delivered_on", "type": "date", "labels": ["delivered"]},
    ],
}


def test_schema_versions(client: TestClient) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    invoice = client.get("/v1/schemas/invoice", headers=h).json()
    assert invoice["version"] == 1 and invoice["versions"] == [1] and invoice["json_schema"]
    assert len(invoice["definition"]["fields"]) == invoice["fields"] == 14

    created = client.post("/v1/schemas", json={"definition": RECEIPT}, headers=h)
    assert created.status_code == 201 and created.json()["version"] == 1
    assert client.post("/v1/schemas", json={"definition": RECEIPT}, headers=h).status_code == 409
    assert client.get("/v1/rules?doc_type=delivery_note", headers=h).json(), "a new type gets default rules"

    v2 = dict(RECEIPT, fields=[*RECEIPT["fields"], {"name": "driver", "type": "text"}])
    updated = client.put("/v1/schemas/delivery_note", json={"definition": v2}, headers=h).json()
    assert updated["version"] == 2 and updated["versions"] == [1, 2] and updated["is_active"]
    old = client.get("/v1/schemas/delivery_note?version=1", headers=h).json()
    assert old["is_active"] is False and old["fields"] == 2
    listed = {s["doc_type"]: s for s in client.get("/v1/schemas", headers=h).json()}
    assert listed["delivery_note"]["version"] == 2
    assert listed["claim_form"]["is_template"] is True  # templates the org has not adopted yet

    bad = dict(RECEIPT, doc_type="bad_one", fields=[{"name": "x"}, {"name": "x"}])
    r = client.post("/v1/schemas", json={"definition": bad}, headers=h)
    assert r.status_code == 422
    assert (
        client.post("/v1/schemas", json={"definition": dict(RECEIPT, doc_type="unknown")}, headers=h).status_code == 422
    )
    assert client.put("/v1/schemas/nope", json={"definition": RECEIPT}, headers=h).status_code == 404


def test_rules_crud_and_catalog(client: TestClient) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    catalog = client.get("/v1/rules/catalog", headers=h).json()
    checks = {c["check"] for c in catalog}
    assert "in_range" in checks
    body = {"doc_type": "invoice", "name": "total.small", "check": "in_range", "params": {"field": "total", "max": 100}}
    created = client.post("/v1/rules", json=body, headers=h)
    assert created.status_code == 201 and created.json()["kind"]
    assert client.post("/v1/rules", json=body, headers=h).status_code == 409
    rule_id = created.json()["id"]
    changed = client.put(f"/v1/rules/{rule_id}", json=dict(body, blocking=False), headers=h).json()
    assert changed["blocking"] is False
    assert client.post("/v1/rules", json=dict(body, name="x.y", check="nope"), headers=h).status_code == 422
    assert client.post("/v1/rules", json=dict(body, name="x.z", doc_type="nope"), headers=h).status_code == 422
    assert client.delete(f"/v1/rules/{rule_id}", headers=h).status_code == 204
    assert client.delete(f"/v1/rules/{rule_id}", headers=h).status_code == 404


def test_rule_dry_run_counts_without_writing(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    for i in range(2):
        upload(client, h, invoice_pdf(number=f"KOS-{i}"), name=f"{i}.pdf")
    run_jobs(platform)
    before = client.get("/v1/documents", headers=h).json()
    rule = {"doc_type": "invoice", "name": "total.small", "check": "in_range", "params": {"field": "total", "max": 100}}
    result = client.post("/v1/rules/test", json={"rule": rule, "limit": 50}, headers=h).json()
    assert result["documents_tested"] == 2 and result["would_fail"] == 2 and result["newly_to_review"] == 2
    assert result["review_rate_before"] == 0.0 and result["review_rate_after"] == 1.0
    assert len(result["examples"]) == 2 and result["examples"][0]["message"]
    assert client.get("/v1/documents", headers=h).json()["counts"] == before["counts"]
    assert client.get("/v1/rules?doc_type=invoice", headers=h).json()
    assert not [r for r in client.get("/v1/rules", headers=h).json() if r["name"] == "total.small"]


def test_eval_runs_are_queued_and_paid_ones_refused(
    client: TestClient, platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    r = client.post("/v1/evals/run", json={"pipeline": "B"}, headers=h)
    assert r.status_code == 400 and "paid" in r.json()["detail"]
    run = client.post("/v1/evals/run", json={"pipeline": "A", "limit": 3}, headers=h)
    assert run.status_code == 202 and run.json()["status"] == "queued" and run.json()["synthetic"] is True
    run_id = run.json()["id"]
    with system_session() as s:
        job = s.scalar(select(Job).where(Job.kind == "eval"))
        assert job is not None and job.payload["eval_run_id"] == run_id and job.payload["limit"] == 3

    from app.evals import runner
    from app.schemas.api import EvalMetrics

    class Outcome:
        metrics = EvalMetrics(field_accuracy=0.9, json_validity=1.0)
        per_field = {"total": 1.0}
        documents = 3

    seen: list[tuple[str, str, int | None]] = []
    monkeypatch.setattr(runner, "run_eval", lambda d, p, limit=None: seen.append((d, p, limit)) or Outcome())
    run_jobs(platform)
    assert seen == [("invoices-synthetic", "A", 3)]
    done = client.get(f"/v1/evals/{run_id}", headers=h).json()
    assert done["status"] == "done" and done["metrics"]["field_accuracy"] == 0.9 and done["documents"] == 3
    assert [e["id"] for e in client.get("/v1/evals", headers=h).json()] == [run_id]


def test_analytics_pipeline_and_ask(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    upload(client, h, invoice_pdf(), name="good.pdf")
    upload(client, h, invoice_pdf(total="2,952.00", number="KOS-2"), name="bad.pdf")
    board = client.get("/v1/pipeline", headers=h).json()
    assert len(board["columns"]["queued"]) == 2 and board["vlm_available"] is False
    run_jobs(platform)
    board = client.get("/v1/pipeline", headers=h).json()
    assert all(not cards for cards in board["columns"].values())
    today = board["today"]
    assert today["done"] == 1 and today["needs_review"] == 1 and today["pages"] == 2 and today["text_pages"] == 2

    stats = client.get("/v1/analytics?days=7", headers=h).json()
    assert stats["documents"] == 2 and stats["straight_through_rate"] == 0.5 and stats["review_rate"] == 0.5
    assert stats["strategies"]["text"] == 2
    assert stats["reasons"][0]["reason"] == "arithmetic" and stats["reasons"][0]["count"] == 1
    assert stats["by_type"][0]["doc_type"] == "invoice" and stats["by_type"][0]["documents"] == 2
    assert sum(d["processed"] for d in stats["per_day"]) == 2

    modes = client.get("/v1/ask/modes", headers=h).json()
    assert modes["available"] == ["keyword"]
    answer = client.post("/v1/ask", json={"question": "What is the total of the Kestrel invoice?"}, headers=h).json()
    assert answer["mode"] == "keyword" and answer["passages"]

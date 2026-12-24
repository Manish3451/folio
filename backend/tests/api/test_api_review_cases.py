"""Review decisions (approve / correct / reject, corrections become eval data), assignment, and cases."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import Correction, FieldRow
from app.db.session import system_session
from app.services.platform import Platform
from tests.api.support import as_user, create_org, invoice_pdf, run_jobs, upload

pytestmark = pytest.mark.db

ANA, BEN = "ana@example.com", "ben@example.com"


def _wrong_total(client: TestClient, platform: Platform, h: dict[str, str], number: str = "KOS-9") -> tuple[str, str]:
    doc_id = upload(client, h, invoice_pdf(total="2,952.00", number=number), name=f"{number}.pdf").json()["document_id"]
    run_jobs(platform)
    item_id = client.get(f"/v1/documents/{doc_id}", headers=h).json()["review_item_id"]
    assert item_id
    return doc_id, item_id


def test_correcting_the_total_reruns_checks_and_finishes_the_document(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id, item_id = _wrong_total(client, platform, h)

    detail = client.get(f"/v1/review/{item_id}", headers=h).json()
    assert detail["document"]["id"] == doc_id
    failing = {c["name"]: c for c in detail["failed_checks"]}
    assert "arithmetic.total" in failing

    r = client.post(
        f"/v1/review/{item_id}",
        json={"action": "correct", "corrections": [{"path": "total", "value": 2592.0}], "note": "typo on invoice"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "corrected" and r.json()["closed_at"]
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "done" and doc["review_reasons"] == []
    total = next(f for f in doc["extraction"]["fields"] if f["path"] == "total")
    assert total["value"] == 2592.0 and total["source"] == "human"
    assert doc["extraction"]["data"]["total"] == 2592.0
    assert {c["name"]: c["status"] for c in doc["extraction"]["checks"]}["arithmetic.total"] == "pass"
    with system_session() as s:
        correction = s.scalar(select(Correction))
        assert correction is not None and correction.old_value == 2952.0 and correction.new_value == 2592.0
        assert s.get(FieldRow, correction.field_id) is not None
    assert client.get("/v1/evals/corrections", headers=h).json() == {"fields": 1, "documents": 1}
    assert "review.corrected" in [e["kind"] for e in client.get(f"/v1/documents/{doc_id}/events", headers=h).json()]
    # closed items cannot be decided twice
    assert client.post(f"/v1/review/{item_id}", json={"action": "approve"}, headers=h).status_code == 409


def test_a_correction_that_does_not_fix_it_keeps_the_item_open(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id, item_id = _wrong_total(client, platform, h)
    r = client.post(
        f"/v1/review/{item_id}",
        json={"action": "correct", "corrections": [{"path": "payment_terms", "value": "Net 45"}]},
        headers=h,
    )
    assert r.json()["status"] == "open" and "arithmetic" in r.json()["reasons"]
    assert client.get(f"/v1/documents/{doc_id}", headers=h).json()["status"] == "needs_review"
    empty = client.post(f"/v1/review/{item_id}", json={"action": "correct", "corrections": []}, headers=h)
    assert empty.status_code == 422


def test_approve_and_reject(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    a_doc, a_item = _wrong_total(client, platform, h, "KOS-A")
    b_doc, b_item = _wrong_total(client, platform, h, "KOS-B")
    assert client.post(f"/v1/review/{a_item}", json={"action": "approve"}, headers=h).json()["status"] == "approved"
    assert client.get(f"/v1/documents/{a_doc}", headers=h).json()["status"] == "done"
    r = client.post(f"/v1/review/{b_item}", json={"action": "reject", "note": "not our vendor"}, headers=h)
    assert r.json()["status"] == "rejected"
    b = client.get(f"/v1/documents/{b_doc}", headers=h).json()
    assert b["status"] == "failed" and b["error"] == "rejected in review: not our vendor"
    assert client.get("/v1/review", headers=h).json()["counts"]["all"] == 0
    closed = client.get("/v1/review?status=all", headers=h).json()
    assert {i["status"] for i in closed["items"]} == {"approved", "rejected"}


def test_assign_only_to_members_and_viewers_cannot_decide(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    _, item_id = _wrong_total(client, platform, h)
    client.post("/v1/org/invitations", json={"email": BEN, "role": "viewer"}, headers=h)
    ben_id = client.get("/v1/me", headers=as_user(BEN)).json()["user"]["id"]
    r = client.post(f"/v1/review/{item_id}/assign", json={"user_id": ben_id}, headers=h)
    assert r.status_code == 200 and r.json()["assigned_to"]["email"] == BEN
    stranger = "00000000-0000-0000-0000-000000000001"
    assert client.post(f"/v1/review/{item_id}/assign", json={"user_id": stranger}, headers=h).status_code == 400
    assert client.post(f"/v1/review/{item_id}", json={"action": "approve"}, headers=as_user(BEN)).status_code == 403


def test_cases_group_documents_and_run_cross_document_checks(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA, template="insurance_claim")
    h = as_user(ANA)
    case = client.post("/v1/cases", json={"kind": "insurance_claim", "title": "Claim CL-1001"}, headers=h)
    assert case.status_code == 201 and case.json()["documents"] == 0
    case_id = case.json()["id"]
    r = client.post(
        f"/v1/cases/{case_id}/documents",
        files={"file": ("invoice.pdf", invoice_pdf(), "application/pdf")},
        headers=h,
    )
    assert r.status_code == 202
    run_jobs(platform)
    detail = client.get(f"/v1/cases/{case_id}", headers=h).json()
    assert detail["documents"] == 1 and detail["items"][0]["case_id"] == case_id
    assert detail["checks"], "cross-document checks ran when the document finished"
    assert {c["name"] for c in detail["checks"]} <= {
        "case.policy_number_match",
        "case.claimant_match",
        "case.incident_in_period",
        "case.claimed_equals_invoices",
        "case.within_limit",
    }
    again = client.post(f"/v1/cases/{case_id}/checks", headers=h).json()
    assert again["id"] == case_id and len(again["checks"]) == len(detail["checks"])
    listed = client.get("/v1/cases", headers=h).json()
    assert listed[0]["id"] == case_id and listed[0]["pages"] == 1
    assert client.get("/v1/documents", params={"case_id": case_id}, headers=h).json()["counts"]["all"] == 1
    missing = "00000000-0000-0000-0000-000000000001"
    assert client.get(f"/v1/cases/{missing}", headers=h).status_code == 404

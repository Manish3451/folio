"""Upload rules (idempotency, duplicates, 415, 413), listing + cursor, isolation between orgs, actions."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import Job
from app.db.session import system_session
from app.services.platform import Platform
from tests.api.support import as_user, create_org, invoice_pdf, run_jobs, upload

pytestmark = pytest.mark.db

ANA, BEN = "ana@example.com", "ben@example.com"


def _jobs() -> int:
    with system_session() as s:
        return s.scalar(select(func.count()).select_from(Job).where(Job.kind == "process")) or 0


def test_same_idempotency_key_returns_same_document_and_no_new_job(client: TestClient) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    first = upload(client, h, invoice_pdf(), key="abc").json()
    again = upload(client, h, invoice_pdf(total="9.99"), key="abc")
    assert again.status_code == 202
    assert again.json()["document_id"] == first["document_id"] and again.json()["idempotent_replay"] is True
    assert _jobs() == 1


def test_same_bytes_inside_the_window_is_a_duplicate(client: TestClient) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    first = upload(client, h, invoice_pdf()).json()
    dup = upload(client, h, invoice_pdf(), name="copy.pdf").json()
    assert dup["document_id"] == first["document_id"]
    assert dup["duplicate"] is True and dup["duplicate_of"] == first["document_id"]
    assert _jobs() == 1


def test_unsupported_type_is_415(client: TestClient) -> None:
    create_org(client, ANA)
    r = client.post(
        "/v1/documents", files={"file": ("notes.txt", b"just some text", "text/plain")}, headers=as_user(ANA)
    )
    assert r.status_code == 415 and "PDF" in r.json()["detail"]


def test_too_large_is_413(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    platform.settings.max_upload_mb = 1
    big = b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10)
    r = upload(client, as_user(ANA), big)
    assert r.status_code == 413 and "1 MB" in r.json()["detail"]


def test_another_org_gets_404_on_my_document(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    create_org(client, BEN, name="Ben's books")
    doc_id = upload(client, as_user(ANA), invoice_pdf()).json()["document_id"]
    run_jobs(platform)
    ben = as_user(BEN)
    for path in ("", "/pages/1", "/events", "/json"):
        assert client.get(f"/v1/documents/{doc_id}{path}", headers=ben).status_code == 404, path
    assert client.delete(f"/v1/documents/{doc_id}", headers=ben).status_code == 404
    assert client.get("/v1/documents", headers=ben).json()["items"] == []
    assert client.get("/v1/review", headers=ben).json()["counts"]["all"] == 0
    # and the same file in Ben's org is NOT a duplicate of Ana's
    assert upload(client, ben, invoice_pdf()).json()["duplicate"] is False


def test_list_filters_counts_and_cursor(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    ids = [
        upload(client, h, invoice_pdf(number=f"INV-{i}"), name=f"INV-{i}.pdf").json()["document_id"] for i in range(3)
    ]
    page = client.get("/v1/documents?limit=2", headers=h).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    assert page["counts"] == {"all": 3, "done": 0, "needs_review": 0, "processing": 3, "failed": 0}
    rest = client.get(f"/v1/documents?limit=2&cursor={page['next_cursor']}", headers=h).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None
    assert {i["id"] for i in page["items"] + rest["items"]} == set(ids)
    assert client.get("/v1/documents?cursor=garbage", headers=h).status_code == 400

    run_jobs(platform)
    done = client.get("/v1/documents?status=done&type=invoice", headers=h).json()
    assert len(done["items"]) == 3 and done["counts"]["done"] == 3
    assert client.get("/v1/documents?status=processing", headers=h).json()["items"] == []
    found = client.get("/v1/documents?q=INV-1", headers=h).json()["items"]
    assert [d["filename"] for d in found] == ["INV-1.pdf"]
    by_vendor = client.get("/v1/documents?q=kestrel", headers=h).json()["items"]
    assert len(by_vendor) == 3


def test_send_to_review_and_delete(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf()).json()["document_id"]
    assert client.post(f"/v1/documents/{doc_id}/review", json={}, headers=h).status_code == 409  # still queued
    run_jobs(platform)
    r = client.post(f"/v1/documents/{doc_id}/review", json={"note": "vendor looks new"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "open" and r.json()["note"] == "vendor looks new"
    doc = client.get(f"/v1/documents/{doc_id}", headers=h).json()
    assert doc["status"] == "needs_review" and doc["review_item_id"] == r.json()["id"]

    assert client.delete(f"/v1/documents/{doc_id}", headers=h).status_code == 204
    assert client.get(f"/v1/documents/{doc_id}", headers=h).status_code == 404
    assert not list(platform.settings.storage_dir.rglob("original.pdf"))


def test_page_not_found_and_json_before_extraction(client: TestClient, platform: Platform) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    doc_id = upload(client, h, invoice_pdf()).json()["document_id"]
    assert client.get(f"/v1/documents/{doc_id}/json", headers=h).status_code == 409
    run_jobs(platform)
    assert client.get(f"/v1/documents/{doc_id}/pages/9", headers=h).status_code == 404


def test_signed_file_links_expire_and_cannot_be_forged(client: TestClient, platform: Platform) -> None:
    storage = platform.storage
    storage.put("orgs/x/documents/y/original.pdf", b"%PDF-1.4 hello", "application/pdf")
    token = storage.make_token("orgs/x/documents/y/original.pdf", 60)  # type: ignore[attr-defined]
    assert client.get(f"/v1/files/{token}").content == b"%PDF-1.4 hello"
    expired = storage.make_token("orgs/x/documents/y/original.pdf", -1)  # type: ignore[attr-defined]
    assert client.get(f"/v1/files/{expired}").status_code == 404
    body, _, sig = token.partition(".")
    assert client.get(f"/v1/files/{body}.{sig[:-2]}xx").status_code == 404


def test_without_a_frontend_build_root_explains_itself(client: TestClient) -> None:
    assert client.get("/v1/nope").status_code == 404
    root = client.get("/")
    assert root.status_code == 200 and "frontend is not built" in root.json()["detail"]


def test_spa_fallback_serves_index_for_app_routes(platform: Platform) -> None:
    from app.main import create_app

    static = platform.settings.static_dir
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<div id=root></div>")
    (static / "assets" / "app.js").write_text("console.log(1)")
    with TestClient(create_app(platform.settings, platform)) as c:
        assert c.get("/app/documents/123").text == "<div id=root></div>"
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/v1/nope").status_code == 404
        assert c.get("/../../etc/passwd").text == "<div id=root></div>"

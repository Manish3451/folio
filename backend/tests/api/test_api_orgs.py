"""Me, orgs (seeding), members + invitations, role guards, usage, providers, health."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.api.support import as_user, create_org

pytestmark = pytest.mark.db

ANA, BEN = "ana@example.com", "ben@example.com"


def test_health_and_auth_config_are_open(client: TestClient) -> None:
    h = client.get("/v1/health").json()
    assert h["status"] == "ok" and h["database"] is True and h["auth_mode"] == "dev"
    assert client.get("/v1/auth/config").json()["mode"] == "dev"


def test_no_credential_is_401_with_json_detail(client: TestClient) -> None:
    r = client.get("/v1/me")
    assert r.status_code == 401
    assert "sign in" in r.json()["detail"]


def test_me_works_with_zero_memberships_then_org_routes_say_why(client: TestClient) -> None:
    me = client.get("/v1/me", headers=as_user(ANA)).json()
    assert me["user"]["email"] == ANA and me["memberships"] == [] and me["current_org_id"] is None
    r = client.get("/v1/org", headers=as_user(ANA))
    assert r.status_code == 403 and "not a member" in r.json()["detail"]


def test_create_org_seeds_template_schemas_and_rules(client: TestClient) -> None:
    org_id = create_org(client, ANA, template="insurance_claim")
    h = as_user(ANA)
    me = client.get("/v1/me", headers=h).json()
    assert me["current_org_id"] == org_id and me["role"] == "owner"
    types = {s["doc_type"]: s for s in client.get("/v1/schemas", headers=h).json()}
    assert {"claim_form", "policy", "medical_report", "invoice"} <= set(types)
    assert all(not s["is_template"] for s in types.values())
    rules = client.get("/v1/rules", headers=h).json()
    names = {(r["doc_type"], r["name"]) for r in rules}
    assert ("invoice", "arithmetic.total") in names
    assert ("case", "case.policy_number_match") in names
    vendor = next(r for r in rules if r["name"] == "vendor.approved")
    assert vendor["enabled"] is False


def test_invitation_is_accepted_on_first_sign_in(client: TestClient) -> None:
    org_id = create_org(client, ANA)
    r = client.post("/v1/org/invitations", json={"email": BEN, "role": "viewer"}, headers=as_user(ANA))
    assert r.status_code == 201 and r.json()["status"] == "invited"
    members = client.get("/v1/org/members", headers=as_user(ANA)).json()
    assert [m["status"] for m in members] == ["active", "invited"]

    me = client.get("/v1/me", headers=as_user(BEN)).json()
    assert me["current_org_id"] == org_id and me["role"] == "viewer"
    members = client.get("/v1/org/members", headers=as_user(ANA)).json()
    assert {m["email"]: m["status"] for m in members} == {ANA: "active", BEN: "active"}


def test_role_guards(client: TestClient) -> None:
    create_org(client, ANA)
    client.post("/v1/org/invitations", json={"email": BEN, "role": "viewer"}, headers=as_user(ANA))
    ben = as_user(BEN)
    assert client.get("/v1/documents", headers=ben).status_code == 200  # viewer reads
    r = client.post("/v1/api-keys", json={"name": "ci"}, headers=ben)
    assert r.status_code == 403 and "admin" in r.json()["detail"]
    assert client.patch("/v1/org", json={"name": "Renamed"}, headers=ben).status_code == 403
    assert (
        client.post("/v1/documents", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}, headers=ben).status_code
        == 403
    )


def test_member_role_changes_keep_one_owner(client: TestClient) -> None:
    create_org(client, ANA)
    ana_id = client.get("/v1/me", headers=as_user(ANA)).json()["user"]["id"]
    r = client.patch(f"/v1/org/members/{ana_id}", json={"role": "admin"}, headers=as_user(ANA))
    assert r.status_code == 409 and "owner" in r.json()["detail"]
    client.post("/v1/org/invitations", json={"email": BEN, "role": "reviewer"}, headers=as_user(ANA))
    ben_id = client.get("/v1/me", headers=as_user(BEN)).json()["user"]["id"]
    r = client.patch(f"/v1/org/members/{ben_id}", json={"role": "admin"}, headers=as_user(ANA))
    assert r.status_code == 200 and r.json()["role"] == "admin"
    # an admin may not touch the owner
    assert client.delete(f"/v1/org/members/{ana_id}", headers=as_user(BEN)).status_code == 403
    assert client.delete(f"/v1/org/members/{ben_id}", headers=as_user(ANA)).status_code == 204


def test_x_org_id_switches_org_and_refuses_strangers(client: TestClient) -> None:
    a = create_org(client, ANA, name="Org A")
    b = create_org(client, ANA, name="Org B")
    assert client.get("/v1/org", headers=as_user(ANA, b)).json()["name"] == "Org B"
    assert client.get("/v1/org", headers=as_user(ANA, a)).json()["name"] == "Org A"
    create_org(client, BEN, name="Ben's")
    r = client.get("/v1/org", headers=as_user(BEN, a))
    assert r.status_code == 403


def test_update_org_usage_and_providers(client: TestClient) -> None:
    create_org(client, ANA)
    h = as_user(ANA)
    assert client.patch("/v1/org", json={"name": "Harbor Ltd"}, headers=h).json()["name"] == "Harbor Ltd"
    usage = client.get("/v1/org/usage", headers=h).json()
    assert usage["pages"] == 0 and usage["page_quota"] == 10000 and usage["days"] == []
    assert client.get("/v1/org/usage?month=2026-13x", headers=h).status_code == 422
    providers = {p["key"]: p for p in client.get("/v1/org/providers", headers=h).json()}
    assert providers["text"]["enabled"] and not providers["llm"]["configured"] and not providers["llm"]["enabled"]
    after = {p["key"]: p for p in client.patch("/v1/org/providers", json={"llm_enabled": True}, headers=h).json()}
    assert after["llm"]["enabled"] is False  # switched on for the org, but the server has no key
    assert client.get("/v1/org", headers=h).json()["settings"]["llm_enabled"] is True


def test_validation_errors_are_one_sentence(client: TestClient) -> None:
    r = client.post("/v1/orgs", json={"name": "x"}, headers=as_user(ANA))
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and "name" in r.json()["detail"]


def test_only_owner_changes_the_spend_cap(client: TestClient) -> None:
    create_org(client, ANA)
    client.post("/v1/org/invitations", json={"email": BEN, "role": "admin"}, headers=as_user(ANA))
    r = client.patch("/v1/org/providers", json={"spend_cap_usd": 5}, headers=as_user(BEN))
    assert r.status_code == 403
    assert client.patch("/v1/org/providers", json={"spend_cap_usd": 5}, headers=as_user(ANA)).status_code == 200
    assert client.get("/v1/org/usage", headers=as_user(ANA)).json()["spend_cap_usd"] == 5.0

"""The CLI's seed-demo is idempotent and gives the dev user an owner membership."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.auth.dev import dev_user_id
from app.cli import DEMO_ORG, main
from app.db.models import Membership, Org, Rule, SchemaRow
from app.db.session import system_session

pytestmark = pytest.mark.db


def test_seed_demo_twice_makes_one_org(clean_db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["seed-demo", "--email", "Demo@Example.com"]) == 0
    assert main(["seed-demo", "--email", "demo@example.com"]) == 0
    assert "already there" in capsys.readouterr().out
    with system_session() as s:
        org = s.scalar(select(Org).where(Org.name == DEMO_ORG))
        assert org is not None and s.scalar(select(func.count()).select_from(Org)) == 1
        role = s.scalar(select(Membership.role).where(Membership.user_id == dev_user_id("demo@example.com")))
        assert role == "owner"
        types = set(s.scalars(select(SchemaRow.doc_type).where(SchemaRow.org_id == org.id)).all())
        assert types == {"invoice", "claim_form", "policy", "medical_report"}
        assert s.scalar(select(func.count()).select_from(Rule).where(Rule.doc_type == "case")) > 0

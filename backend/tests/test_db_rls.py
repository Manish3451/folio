"""Row Level Security: the second lock. Org A's transaction cannot read or write org B's rows."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError

from app.db.models import Case, Org
from app.db.session import org_session, system_session

pytestmark = pytest.mark.db


def test_org_cannot_see_or_write_another_org(clean_db: str) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    with system_session() as s:
        s.add_all([Org(id=a, name="A", settings={}), Org(id=b, name="B", settings={})])
        s.flush()
        s.add_all(
            [Case(org_id=a, kind="insurance_claim", title="a"), Case(org_id=b, kind="insurance_claim", title="b")]
        )

    with org_session(a) as s:
        assert s.scalars(select(Case.title)).all() == ["a"]
        assert s.scalars(select(Org.name)).all() == ["A"]

    with pytest.raises(ProgrammingError, match="row-level security"), org_session(a) as s:
        s.add(Case(org_id=b, kind="insurance_claim", title="sneak"))
        s.flush()

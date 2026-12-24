"""Org configuration: versioned schemas (what to extract) and verification rules (what to check)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update

from app.db.models import Rule, SchemaRow
from app.repositories.base import OrgRepository


class SchemaRepository(OrgRepository):
    def active(self) -> list[SchemaRow]:
        """The newest version of each of this org's types (what the classifier chooses between)."""
        return list(
            self.session.scalars(
                select(SchemaRow)
                .where(SchemaRow.org_id == self.org_id, SchemaRow.is_active.is_(True))
                .order_by(SchemaRow.doc_type)
            ).all()
        )

    def templates(self) -> list[SchemaRow]:
        """Built-in templates shared by every org (org_id NULL), newest version per type."""
        return list(
            self.session.scalars(
                select(SchemaRow)
                .where(SchemaRow.org_id.is_(None), SchemaRow.is_template.is_(True), SchemaRow.is_active.is_(True))
                .order_by(SchemaRow.doc_type)
            ).all()
        )

    def get(self, schema_id: uuid.UUID) -> SchemaRow | None:
        return self.session.scalar(select(SchemaRow).where(SchemaRow.org_id == self.org_id, SchemaRow.id == schema_id))

    def active_for(self, doc_type: str) -> SchemaRow | None:
        return self.session.scalar(
            select(SchemaRow).where(
                SchemaRow.org_id == self.org_id, SchemaRow.doc_type == doc_type, SchemaRow.is_active.is_(True)
            )
        )

    def version(self, doc_type: str, version: int) -> SchemaRow | None:
        return self.session.scalar(
            select(SchemaRow).where(
                SchemaRow.org_id == self.org_id, SchemaRow.doc_type == doc_type, SchemaRow.version == version
            )
        )

    def versions(self, doc_type: str) -> list[int]:
        return list(
            self.session.scalars(
                select(SchemaRow.version)
                .where(SchemaRow.org_id == self.org_id, SchemaRow.doc_type == doc_type)
                .order_by(SchemaRow.version)
            ).all()
        )

    def max_version(self, doc_type: str) -> int:
        return (
            self.session.scalar(
                select(func.max(SchemaRow.version)).where(
                    SchemaRow.org_id == self.org_id, SchemaRow.doc_type == doc_type
                )
            )
            or 0
        )

    def deactivate(self, doc_type: str) -> None:
        self.session.execute(
            update(SchemaRow)
            .where(SchemaRow.org_id == self.org_id, SchemaRow.doc_type == doc_type)
            .values(is_active=False)
        )


class RuleRepository(OrgRepository):
    def list(self, doc_type: str | None = None) -> list[Rule]:
        stmt = select(Rule).where(Rule.org_id == self.org_id)
        if doc_type:
            stmt = stmt.where(Rule.doc_type == doc_type)
        return list(self.session.scalars(stmt.order_by(Rule.doc_type, Rule.name)).all())

    def enabled(self, doc_type: str) -> list[Rule]:
        return list(
            self.session.scalars(
                select(Rule)
                .where(Rule.org_id == self.org_id, Rule.doc_type == doc_type, Rule.enabled.is_(True))
                .order_by(Rule.name)
            ).all()
        )

    def get(self, rule_id: uuid.UUID) -> Rule | None:
        return self.session.scalar(select(Rule).where(Rule.org_id == self.org_id, Rule.id == rule_id))

    def by_name(self, doc_type: str, name: str) -> Rule | None:
        return self.session.scalar(
            select(Rule).where(Rule.org_id == self.org_id, Rule.doc_type == doc_type, Rule.name == name)
        )

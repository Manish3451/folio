"""Review items (the human queue), corrections (what people changed) and cases."""

from __future__ import annotations

import uuid

from sqlalchemy import and_, any_, delete, func, or_, select

from app.db.models import Case, CaseCheck, Correction, ReviewItem
from app.repositories.base import OrgRepository, decode_cursor


class ReviewRepository(OrgRepository):
    def get(self, item_id: uuid.UUID) -> ReviewItem | None:
        return self.session.scalar(select(ReviewItem).where(ReviewItem.org_id == self.org_id, ReviewItem.id == item_id))

    def open_for_document(self, document_id: uuid.UUID) -> ReviewItem | None:
        return self.session.scalar(
            select(ReviewItem).where(
                ReviewItem.org_id == self.org_id,
                ReviewItem.document_id == document_id,
                ReviewItem.status == "open",
            )
        )

    def open_for_case(self, case_id: uuid.UUID) -> ReviewItem | None:
        return self.session.scalar(
            select(ReviewItem).where(
                ReviewItem.org_id == self.org_id,
                ReviewItem.case_id == case_id,
                ReviewItem.document_id.is_(None),
                ReviewItem.status == "open",
            )
        )

    def list(self, status: str | None, reason: str | None, cursor: str | None, limit: int) -> list[ReviewItem]:
        stmt = select(ReviewItem).where(ReviewItem.org_id == self.org_id)
        if status:
            stmt = stmt.where(ReviewItem.status == status)
        if reason:
            stmt = stmt.where(any_(ReviewItem.reasons) == reason)
        if cursor:
            at, row_id = decode_cursor(cursor)
            stmt = stmt.where(
                or_(ReviewItem.created_at < at, and_(ReviewItem.created_at == at, ReviewItem.id < row_id))
            )
        stmt = stmt.order_by(ReviewItem.created_at.desc(), ReviewItem.id.desc()).limit(limit + 1)
        return list(self.session.scalars(stmt).all())

    def counts_by_reason(self, status: str | None) -> tuple[int, dict[str, int]]:
        base = select(ReviewItem).where(ReviewItem.org_id == self.org_id)
        if status:
            base = base.where(ReviewItem.status == status)
        sub = base.subquery()
        total = self.session.scalar(select(func.count()).select_from(sub)) or 0
        reason = func.unnest(sub.c.reasons).label("reason")
        inner = select(reason).select_from(sub).subquery()
        rows = self.session.execute(select(inner.c.reason, func.count()).group_by(inner.c.reason)).all()
        return total, {r: n for r, n in rows}

    def corrections_count(self) -> tuple[int, int]:
        """(corrected fields, documents with at least one correction)."""
        row = self.session.execute(
            select(func.count(), func.count(func.distinct(Correction.document_id))).where(
                Correction.org_id == self.org_id
            )
        ).one()
        return int(row[0]), int(row[1])


class CaseRepository(OrgRepository):
    def get(self, case_id: uuid.UUID) -> Case | None:
        return self.session.scalar(select(Case).where(Case.org_id == self.org_id, Case.id == case_id))

    def list(self) -> list[Case]:
        return list(
            self.session.scalars(
                select(Case).where(Case.org_id == self.org_id).order_by(Case.updated_at.desc()).limit(500)
            ).all()
        )

    def checks(self, case_id: uuid.UUID) -> list[CaseCheck]:
        return list(
            self.session.scalars(
                select(CaseCheck)
                .where(CaseCheck.org_id == self.org_id, CaseCheck.case_id == case_id)
                .order_by(CaseCheck.name)
            ).all()
        )

    def checks_for(self, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[CaseCheck]]:
        out: dict[uuid.UUID, list[CaseCheck]] = {c: [] for c in case_ids}
        if not case_ids:
            return out
        for row in self.session.scalars(
            select(CaseCheck).where(CaseCheck.org_id == self.org_id, CaseCheck.case_id.in_(case_ids))
        ).all():
            out[row.case_id].append(row)
        return out

    def replace_checks(self, case_id: uuid.UUID, rows: list[CaseCheck]) -> None:
        """The latest run replaces the previous one."""
        self.session.execute(delete(CaseCheck).where(CaseCheck.org_id == self.org_id, CaseCheck.case_id == case_id))
        self.session.add_all(rows)
        self.session.flush()

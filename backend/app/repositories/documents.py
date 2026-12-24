"""Documents and everything read from them: pages, lines, events, extractions, fields, checks."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, and_, delete, func, or_, select, update

from app.db.models import CheckRow, Document, Event, Extraction, FieldRow, LineRow, PageRow
from app.repositories.base import OrgRepository, decode_cursor

IN_FLIGHT = ("queued", "reading", "classifying", "extracting", "verifying")


@dataclass
class DocumentFilters:
    status: str | None = None  # a DocumentStatus, or "processing" = any in-flight state
    doc_type: str | None = None
    q: str | None = None  # matches filename, or vendor / invoice number in the current extraction
    case_id: uuid.UUID | None = None
    days: int | None = None


class DocumentRepository(OrgRepository):
    # ---- documents ----
    def get(self, document_id: uuid.UUID) -> Document | None:
        return self.session.scalar(select(Document).where(Document.org_id == self.org_id, Document.id == document_id))

    def get_for_update(self, document_id: uuid.UUID) -> Document | None:
        return self.session.scalar(
            select(Document).where(Document.org_id == self.org_id, Document.id == document_id).with_for_update()
        )

    def by_idempotency_key(self, key: str) -> Document | None:
        return self.session.scalar(
            select(Document).where(Document.org_id == self.org_id, Document.idempotency_key == key)
        )

    def recent_with_sha(self, sha256: str, hours: int) -> Document | None:
        """The newest earlier upload with the same bytes inside the duplicate window (failed ones do not count)."""
        since = datetime.now(UTC) - timedelta(hours=hours)
        return self.session.scalar(
            select(Document)
            .where(
                Document.org_id == self.org_id,
                Document.sha256 == sha256,
                Document.created_at >= since,
                Document.status != "failed",
            )
            .order_by(Document.created_at.desc())
            .limit(1)
        )

    def _filtered(self, f: DocumentFilters) -> Select[tuple[Document]]:
        stmt = select(Document).where(Document.org_id == self.org_id)
        if f.case_id:
            stmt = stmt.where(Document.case_id == f.case_id)
        if f.doc_type:
            stmt = stmt.where(Document.doc_type == f.doc_type)
        if f.days:
            stmt = stmt.where(Document.created_at >= datetime.now(UTC) - timedelta(days=f.days))
        if f.q:
            like = f"%{f.q.strip()}%"
            in_data = (
                select(Extraction.document_id)
                .where(
                    Extraction.org_id == self.org_id,
                    Extraction.is_current.is_(True),
                    or_(
                        Extraction.data["vendor_name"].astext.ilike(like),
                        Extraction.data["invoice_number"].astext.ilike(like),
                        Extraction.data["claim_number"].astext.ilike(like),
                        Extraction.data["policy_number"].astext.ilike(like),
                    ),
                )
                .scalar_subquery()
            )
            stmt = stmt.where(or_(Document.filename.ilike(like), Document.id.in_(in_data)))
        return stmt

    def list(self, f: DocumentFilters, cursor: str | None, limit: int) -> list[Document]:
        stmt = self._filtered(f)
        if f.status == "processing":
            stmt = stmt.where(Document.status.in_(IN_FLIGHT))
        elif f.status:
            stmt = stmt.where(Document.status == f.status)
        if cursor:
            at, row_id = decode_cursor(cursor)
            stmt = stmt.where(or_(Document.created_at < at, and_(Document.created_at == at, Document.id < row_id)))
        stmt = stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit + 1)
        return list(self.session.scalars(stmt).all())

    def status_counts(self, f: DocumentFilters) -> dict[str, int]:
        """Counts per status for the same filters except status itself (the inbox tabs)."""
        sub = self._filtered(f).subquery()
        rows = self.session.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all()
        return {status: n for status, n in rows}

    def in_flight(self) -> list[Document]:
        return list(
            self.session.scalars(
                select(Document)
                .where(Document.org_id == self.org_id, Document.status.in_(IN_FLIGHT))
                .order_by(Document.created_at)
                .limit(500)
            ).all()
        )

    def in_case(self, case_id: uuid.UUID) -> list[Document]:
        return list(
            self.session.scalars(
                select(Document)
                .where(Document.org_id == self.org_id, Document.case_id == case_id)
                .order_by(Document.created_at)
            ).all()
        )

    def since(self, since: datetime) -> list[Document]:
        return list(
            self.session.scalars(
                select(Document).where(Document.org_id == self.org_id, Document.created_at >= since)
            ).all()
        )

    # ---- pages and lines ----
    def pages(self, document_id: uuid.UUID) -> list[PageRow]:
        return list(
            self.session.scalars(
                select(PageRow)
                .where(PageRow.org_id == self.org_id, PageRow.document_id == document_id)
                .order_by(PageRow.number)
            ).all()
        )

    def pages_for(self, document_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[PageRow]]:
        out: dict[uuid.UUID, list[PageRow]] = {d: [] for d in document_ids}
        if not document_ids:
            return out
        rows = self.session.scalars(
            select(PageRow)
            .where(PageRow.org_id == self.org_id, PageRow.document_id.in_(document_ids))
            .order_by(PageRow.number)
        ).all()
        for row in rows:
            out[row.document_id].append(row)
        return out

    def page(self, document_id: uuid.UUID, number: int) -> PageRow | None:
        return self.session.scalar(
            select(PageRow).where(
                PageRow.org_id == self.org_id, PageRow.document_id == document_id, PageRow.number == number
            )
        )

    def lines(self, document_id: uuid.UUID) -> list[LineRow]:
        return list(
            self.session.scalars(
                select(LineRow)
                .where(LineRow.org_id == self.org_id, LineRow.document_id == document_id)
                .order_by(LineRow.page_id, LineRow.number)
            ).all()
        )

    def lines_of_page(self, page_id: uuid.UUID) -> list[LineRow]:
        return list(
            self.session.scalars(
                select(LineRow)
                .where(LineRow.org_id == self.org_id, LineRow.page_id == page_id)
                .order_by(LineRow.number)
            ).all()
        )

    def delete_read_output(self, document_id: uuid.UUID) -> None:
        """Remove pages + lines (lines cascade), used before a full re-read."""
        self.session.execute(delete(PageRow).where(PageRow.org_id == self.org_id, PageRow.document_id == document_id))

    # ---- events ----
    def events(self, document_id: uuid.UUID) -> list[Event]:
        return list(
            self.session.scalars(
                select(Event)
                .where(Event.org_id == self.org_id, Event.document_id == document_id)
                .order_by(Event.created_at, Event.id)
            ).all()
        )

    def stage_event(self, document_id: uuid.UUID, kind: str, run: str) -> Event | None:
        """The event a finished pipeline stage left for this run (how a retry knows to skip it)."""
        return self.session.scalar(
            select(Event)
            .where(
                Event.org_id == self.org_id,
                Event.document_id == document_id,
                Event.kind == kind,
                Event.data["run"].astext == run,
            )
            .order_by(Event.created_at.desc())
            .limit(1)
        )

    def latest_event(self, document_id: uuid.UUID, kind: str) -> Event | None:
        return self.session.scalar(
            select(Event)
            .where(Event.org_id == self.org_id, Event.document_id == document_id, Event.kind == kind)
            .order_by(Event.created_at.desc())
            .limit(1)
        )

    def page_read_counts(self, document_ids: list[uuid.UUID], since: datetime) -> dict[uuid.UUID, int]:
        """Pages read so far per in-flight document: distinct pages with a "page.read" event (retries repeat)."""
        if not document_ids:
            return {}
        rows = self.session.execute(
            select(Event.document_id, func.count(func.distinct(Event.data["page"].astext)))
            .where(
                Event.org_id == self.org_id,
                Event.document_id.in_(document_ids),
                Event.kind == "page.read",
                Event.created_at >= since,
            )
            .group_by(Event.document_id)
        ).all()
        return {doc_id: n for doc_id, n in rows}

    # ---- extractions ----
    def current_extraction(self, document_id: uuid.UUID) -> Extraction | None:
        return self.session.scalar(
            select(Extraction)
            .where(
                Extraction.org_id == self.org_id,
                Extraction.document_id == document_id,
                Extraction.is_current.is_(True),
            )
            .order_by(Extraction.created_at.desc())
            .limit(1)
        )

    def current_extractions(self, document_ids: list[uuid.UUID]) -> dict[uuid.UUID, Extraction]:
        if not document_ids:
            return {}
        rows = self.session.scalars(
            select(Extraction).where(
                Extraction.org_id == self.org_id,
                Extraction.document_id.in_(document_ids),
                Extraction.is_current.is_(True),
            )
        ).all()
        return {e.document_id: e for e in rows}

    def retire_extractions(self, document_id: uuid.UUID) -> None:
        """Older results stay for history, but only one is current."""
        self.session.execute(
            update(Extraction)
            .where(Extraction.org_id == self.org_id, Extraction.document_id == document_id)
            .values(is_current=False)
        )

    def recent_current_extractions(self, doc_type: str, limit: int) -> list[tuple[Extraction, Document]]:
        rows = self.session.execute(
            select(Extraction, Document)
            .join(Document, Document.id == Extraction.document_id)
            .where(
                Extraction.org_id == self.org_id,
                Extraction.is_current.is_(True),
                Extraction.doc_type == doc_type,
            )
            .order_by(Extraction.created_at.desc())
            .limit(limit)
        ).all()
        return [(e, d) for e, d in rows]

    def find_duplicate_invoice(self, vendor: str, number: str, exclude: uuid.UUID) -> uuid.UUID | None:
        """An earlier current extraction of this org with the same vendor + invoice number."""
        return self.session.scalar(
            select(Extraction.document_id)
            .join(Document, Document.id == Extraction.document_id)
            .where(
                Extraction.org_id == self.org_id,
                Extraction.is_current.is_(True),
                Extraction.document_id != exclude,
                func.lower(Extraction.data["vendor_name"].astext) == vendor.lower(),
                func.lower(Extraction.data["invoice_number"].astext) == number.lower(),
                Document.status != "failed",
            )
            .order_by(Extraction.created_at)
            .limit(1)
        )

    def fields(self, extraction_id: uuid.UUID) -> list[FieldRow]:
        return list(
            self.session.scalars(
                select(FieldRow)
                .where(FieldRow.org_id == self.org_id, FieldRow.extraction_id == extraction_id)
                .order_by(FieldRow.page.nulls_last(), FieldRow.path)
            ).all()
        )

    def fields_for(self, extraction_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[FieldRow]]:
        out: dict[uuid.UUID, list[FieldRow]] = {e: [] for e in extraction_ids}
        if not extraction_ids:
            return out
        for row in self.session.scalars(
            select(FieldRow).where(FieldRow.org_id == self.org_id, FieldRow.extraction_id.in_(extraction_ids))
        ).all():
            out[row.extraction_id].append(row)
        return out

    def checks(self, extraction_id: uuid.UUID) -> list[CheckRow]:
        return list(
            self.session.scalars(
                select(CheckRow)
                .where(CheckRow.org_id == self.org_id, CheckRow.extraction_id == extraction_id)
                .order_by(CheckRow.name)
            ).all()
        )

    def checks_for(self, extraction_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[CheckRow]]:
        out: dict[uuid.UUID, list[CheckRow]] = {e: [] for e in extraction_ids}
        if not extraction_ids:
            return out
        for row in self.session.scalars(
            select(CheckRow).where(CheckRow.org_id == self.org_id, CheckRow.extraction_id.in_(extraction_ids))
        ).all():
            out[row.extraction_id].append(row)
        return out

    def replace_checks(self, extraction_id: uuid.UUID, rows: list[CheckRow]) -> None:
        self.session.execute(
            delete(CheckRow).where(CheckRow.org_id == self.org_id, CheckRow.extraction_id == extraction_id)
        )
        self.session.add_all(rows)
        self.session.flush()

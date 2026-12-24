"""Run RV's checks on a saved document, from stored rows (no file read, no OCR, no model call).

Three callers, one function, so they can never disagree:
    pipeline verify stage   checks on a fresh extraction
    review "correct"        a person fixed a value ─▶ the same checks run again on the new data
    rules dry run           a candidate rule on the last N extractions, nothing written

    pages+lines ─▶ ParsedDoc ┐
    extraction+fields ─▶ ExtractionResult ├─▶ run_checks(doc, extraction, schema, rules, ctx) ─▶ [CheckResult]
    schema row ─▶ DocSchema  │
    enabled rules ─▶ [RuleConfig] ┘
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Document, Extraction, SchemaRow
from app.domain.checks import CheckResult, RuleConfig, VerifyContext
from app.domain.extraction import ExtractionResult
from app.domain.parsed import ParsedDoc
from app.domain.schema import DocSchema
from app.repositories import mappers
from app.repositories.config import RuleRepository, SchemaRepository
from app.repositories.documents import DocumentRepository
from app.verify.engine import run_checks

READ_EVENT = "read"  # the read stage's event; its data["meta"] holds tables + warnings


@dataclass
class SavedInputs:
    parsed: ParsedDoc
    extraction: Extraction
    result: ExtractionResult
    schema: DocSchema


def load_parsed(repo: DocumentRepository, doc: Document) -> ParsedDoc:
    read = repo.latest_event(doc.id, READ_EVENT)
    meta = (read.data or {}).get("meta") if read else None
    return mappers.parsed_doc(doc, repo.pages(doc.id), repo.lines(doc.id), meta)


def schema_for(session: Session, org_id: uuid.UUID, extraction: Extraction) -> DocSchema | None:
    """The exact schema version the extraction was made with (old results keep theirs)."""
    schemas = SchemaRepository(session, org_id)
    row: SchemaRow | None = schemas.get(extraction.schema_id) if extraction.schema_id else None
    row = (
        row
        or schemas.version(extraction.doc_type, extraction.schema_version)
        or schemas.active_for(extraction.doc_type)
    )
    return mappers.doc_schema(row) if row else None


def load_inputs(session: Session, org_id: uuid.UUID, doc: Document) -> SavedInputs | None:
    repo = DocumentRepository(session, org_id)
    ext = repo.current_extraction(doc.id)
    if ext is None:
        return None
    schema = schema_for(session, org_id, ext)
    if schema is None:
        return None
    result = mappers.extraction_result(ext, repo.fields(ext.id))
    return SavedInputs(parsed=load_parsed(repo, doc), extraction=ext, result=result, schema=schema)


def org_rules(session: Session, org_id: uuid.UUID, doc_type: str) -> list[RuleConfig]:
    return [mappers.rule_config(r) for r in RuleRepository(session, org_id).enabled(doc_type)]


def make_context(repo: DocumentRepository, doc: Document, parsed: ParsedDoc) -> VerifyContext:
    def find_duplicate(data: dict[str, Any]) -> str | None:
        vendor, number = data.get("vendor_name"), data.get("invoice_number")
        if not vendor or not number:
            return None
        found = repo.find_duplicate_invoice(str(vendor), str(number), exclude=doc.id)
        return str(found) if found else None

    return VerifyContext(
        today=datetime.now(UTC).date(),
        find_duplicate=find_duplicate,
        low_quality_pages={p.number for p in parsed.pages if p.low_quality},
    )


def check_saved(
    session: Session, org_id: uuid.UUID, doc: Document, inputs: SavedInputs, rules: list[RuleConfig] | None = None
) -> list[CheckResult]:
    """Run the org's enabled rules (or the given ones) on a saved document. Writes nothing."""
    repo = DocumentRepository(session, org_id)
    if rules is None:
        rules = org_rules(session, org_id, inputs.extraction.doc_type)
    return run_checks(inputs.parsed, inputs.result, inputs.schema, rules, make_context(repo, doc, inputs.parsed))


def save_checks(session: Session, org_id: uuid.UUID, extraction_id: uuid.UUID, checks: list[CheckResult]) -> None:
    DocumentRepository(session, org_id).replace_checks(
        extraction_id, [mappers.check_row(extraction_id, org_id, c) for c in checks]
    )

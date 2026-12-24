"""Convert between domain objects (what DA/RV code works with) and database rows (what we store).

    ParsedDoc        ⇄ pages + lines (+ tables/warnings kept in the "read" stage event)
    ExtractionResult ⇄ extractions + fields
    DocSchema        ⇄ schemas.definition
    RuleConfig       ⇄ rules
    CheckResult      ⇄ checks

Why rebuild domain objects from rows: a retry, a review correction and a rule dry-run must all run the
SAME checks on the SAME inputs the pipeline saw, without reading the file (or paying for OCR) again.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.db.models import CheckRow, Document, Extraction, FieldRow, LineRow, PageRow, Rule, SchemaRow
from app.domain.checks import CheckResult, RuleConfig
from app.domain.extraction import DroppedValue, Evidence, ExtractedField, ExtractionResult
from app.domain.parsed import Box, Line, Page, ParsedDoc, Table
from app.domain.schema import DocSchema


def box_dict(box: Box | None) -> dict[str, float] | None:
    return box.model_dump() if box else None


def box_of(data: dict[str, Any] | None) -> Box | None:
    return Box.model_validate(data) if data else None


# ---- ParsedDoc ----


def page_rows(doc_id: uuid.UUID, org_id: uuid.UUID, page: Page, seconds: float) -> tuple[PageRow, list[LineRow]]:
    row = PageRow(
        id=uuid.uuid4(),
        document_id=doc_id,
        org_id=org_id,
        number=page.number,
        width=page.width,
        height=page.height,
        angle=page.angle,
        strategy=page.strategy,
        strategy_reason=page.strategy_reason,
        mean_confidence=page.mean_confidence,
        low_quality=page.low_quality,
        seconds=round(seconds, 3),
    )
    lines = [
        LineRow(
            page_id=row.id,
            document_id=doc_id,
            org_id=org_id,
            number=line.number,
            text=line.text,
            confidence=line.confidence,
            box=box_dict(line.box),
        )
        for line in page.lines
    ]
    return row, lines


def parsed_doc(
    document: Document, pages: list[PageRow], lines: list[LineRow], read_meta: dict[str, Any] | None = None
) -> ParsedDoc:
    by_page: dict[uuid.UUID, list[LineRow]] = {}
    for line in lines:
        by_page.setdefault(line.page_id, []).append(line)
    meta = read_meta or {}
    return ParsedDoc(
        filename=document.filename,
        file_type="pdf" if document.mime == "application/pdf" else "image",
        pages=[
            Page(
                number=p.number,
                width=p.width,
                height=p.height,
                angle=p.angle,
                strategy=p.strategy,  # type: ignore[arg-type]
                strategy_reason=p.strategy_reason,
                mean_confidence=p.mean_confidence,
                low_quality=p.low_quality,
                lines=[
                    Line(page=p.number, number=ln.number, text=ln.text, confidence=ln.confidence, box=box_of(ln.box))
                    for ln in sorted(by_page.get(p.id, []), key=lambda x: x.number)
                ],
            )
            for p in sorted(pages, key=lambda x: x.number)
        ],
        tables=[Table.model_validate(t) for t in meta.get("tables", [])],
        warnings=list(meta.get("warnings", [])),
    )


def read_meta(doc: ParsedDoc) -> dict[str, Any]:
    """The parts of a ParsedDoc that have no table of their own."""
    return {"tables": [t.model_dump() for t in doc.tables], "warnings": doc.warnings, "cost_usd": doc.cost_usd}


# ---- extraction ----


def field_row(extraction_id: uuid.UUID, org_id: uuid.UUID, f: ExtractedField) -> FieldRow:
    ev = f.evidence
    return FieldRow(
        extraction_id=extraction_id,
        org_id=org_id,
        path=f.path,
        value=f.value,
        confidence=f.confidence,
        page=ev.page if ev else None,
        box=box_dict(ev.box) if ev else None,
        quote=ev.quote if ev else None,
        ocr_confidence=ev.ocr_confidence if ev else None,
        source=f.source,
    )


def extracted_field(row: FieldRow) -> ExtractedField:
    evidence = None
    if row.page is not None and row.quote is not None:
        evidence = Evidence(
            page=row.page,
            box=box_of(row.box),
            quote=row.quote,
            ocr_confidence=row.ocr_confidence if row.ocr_confidence is not None else 1.0,
        )
    return ExtractedField(
        path=row.path,
        value=row.value,
        confidence=row.confidence,
        evidence=evidence,
        source=row.source,  # type: ignore[arg-type]
    )


def extraction_result(extraction: Extraction, fields: list[FieldRow]) -> ExtractionResult:
    return ExtractionResult(
        doc_type=extraction.doc_type,
        schema_version=extraction.schema_version,
        pipeline=extraction.pipeline,  # type: ignore[arg-type]
        data=extraction.data,
        fields=[extracted_field(f) for f in fields],
        dropped=dropped_values(extraction),
        valid=extraction.valid,
        validation_errors=list(extraction.validation_errors),
        cost_usd=extraction.cost_usd,
        warnings=list(extraction.warnings),
    )


def dropped_values(extraction: Extraction) -> list[DroppedValue]:
    return [DroppedValue.model_validate(d) for d in (extraction.dropped or {}).get("items", [])]


# ---- schemas, rules, checks ----


def doc_schema(row: SchemaRow) -> DocSchema:
    schema = DocSchema.model_validate(row.definition)
    return schema.model_copy(update={"version": row.version, "doc_type": row.doc_type})


def rule_config(row: Rule) -> RuleConfig:
    return RuleConfig(
        name=row.name,
        doc_type=row.doc_type,
        kind=row.kind,  # type: ignore[arg-type]
        check=row.check,
        params=row.params or {},
        blocking=row.blocking,
        enabled=row.enabled,
        description=row.description,
    )


def check_row(extraction_id: uuid.UUID, org_id: uuid.UUID, c: CheckResult) -> CheckRow:
    return CheckRow(
        extraction_id=extraction_id,
        org_id=org_id,
        name=c.name,
        kind=c.kind,
        status=c.status,
        blocking=c.blocking,
        message=c.message,
        reason=c.reason,
        field_paths=list(c.field_paths),
        expected=c.expected,
    )


def check_result(row: CheckRow) -> CheckResult:
    return CheckResult(
        name=row.name,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        blocking=row.blocking,
        message=row.message,
        reason=row.reason,  # type: ignore[arg-type]
        field_paths=list(row.field_paths or []),
        expected=row.expected,
    )

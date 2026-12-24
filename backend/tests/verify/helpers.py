"""Hand-built invoices for the check tests: a page of text, the fields read from it, and its schema.

The numbers match the case.html / review mockup example: 2,400.00 + 192.00 = 2,592.00.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.domain.checks import VerifyContext
from app.domain.extraction import Evidence, ExtractedField, ExtractionResult
from app.domain.parsed import Line, Page, ParsedDoc
from app.domain.schema import DocSchema, FieldSpec
from app.verify.registry import CheckInput

TODAY = date(2026, 12, 24)

INVOICE_SCHEMA = DocSchema(
    doc_type="invoice",
    title="Invoice",
    fields=[
        FieldSpec(name="vendor_name", required=True),
        FieldSpec(name="invoice_number", required=True),
        FieldSpec(name="issue_date", type="date", required=True),
        FieldSpec(name="due_date", type="date"),
        FieldSpec(name="currency"),
        FieldSpec(
            name="line_items",
            type="table",
            columns=[
                FieldSpec(name="description"),
                FieldSpec(name="quantity", type="number"),
                FieldSpec(name="unit_price", type="money"),
                FieldSpec(name="amount", type="money"),
            ],
        ),
        FieldSpec(name="subtotal", type="money"),
        FieldSpec(name="tax", type="money"),
        FieldSpec(name="total", type="money", required=True),
    ],
)

PAGE_LINES = [
    "Alder Freight Inc.",
    "Invoice No: ALD-5498",
    "Invoice date: 2026-11-14",
    "Due date: 2026-12-14",
    "Linehaul 2 x 1,000.00 2,000.00",
    "Fuel surcharge 1 x 400.00 400.00",
    "Subtotal 2,400.00",
    "Tax 192.00",
    "Total 2,592.00",
]

# path -> (value, quote)
GOOD: dict[str, tuple[Any, str]] = {
    "vendor_name": ("Alder Freight Inc.", "Alder Freight Inc."),
    "invoice_number": ("ALD-5498", "Invoice No: ALD-5498"),
    "issue_date": ("2026-11-14", "Invoice date: 2026-11-14"),
    "due_date": ("2026-12-14", "Due date: 2026-12-14"),
    "subtotal": (2400.0, "Subtotal 2,400.00"),
    "tax": (192.0, "Tax 192.00"),
    "total": (2592.0, "Total 2,592.00"),
}

LINES = [
    {"description": "Linehaul", "quantity": 2, "unit_price": 1000.0, "amount": 2000.0},
    {"description": "Fuel surcharge", "quantity": 1, "unit_price": 400.0, "amount": 400.0},
]


def parsed(lines: list[str] | None = None, *, low_quality: bool = False) -> ParsedDoc:
    texts = PAGE_LINES if lines is None else lines
    page = Page(
        number=1,
        width=612,
        height=792,
        low_quality=low_quality,
        lines=[Line(page=1, number=i + 1, text=t) for i, t in enumerate(texts)],
    )
    return ParsedDoc(filename="ALD-5498.pdf", file_type="pdf", pages=[page])


def extraction(
    overrides: dict[str, Any] | None = None,
    *,
    drop: tuple[str, ...] = (),
    quotes: dict[str, str] | None = None,
    confidence: dict[str, float] | None = None,
    lines: list[dict[str, Any]] | None = None,
    valid: bool = True,
) -> ExtractionResult:
    """The good invoice, with some values changed (overrides), removed (drop) or re-quoted (quotes)."""
    overrides, quotes, confidence = overrides or {}, quotes or {}, confidence or {}
    data: dict[str, Any] = {"line_items": LINES if lines is None else lines}
    fields: list[ExtractedField] = []
    for path, (value, quote) in GOOD.items():
        if path in drop:
            continue
        value = overrides.get(path, value)
        data[path] = value
        ev = Evidence(page=1, quote=quotes.get(path, quote))
        fields.append(ExtractedField(path=path, value=value, confidence=confidence.get(path, 0.95), evidence=ev))
    return ExtractionResult(doc_type="invoice", schema_version=1, data=data, fields=fields, valid=valid)


def check_input(
    params: dict[str, Any] | None = None,
    ext: ExtractionResult | None = None,
    doc: ParsedDoc | None = None,
    ctx: VerifyContext | None = None,
) -> CheckInput:
    return CheckInput(
        doc=doc or parsed(),
        extraction=ext or extraction(),
        schema=INVOICE_SCHEMA,
        ctx=ctx or VerifyContext(today=TODAY),
        params=params or {},
    )

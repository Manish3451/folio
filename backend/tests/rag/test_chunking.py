"""Chunking: pages and headings become sections, tables their own chunk, key values one 'fields' chunk."""

from __future__ import annotations

from app.domain.extraction import Evidence, ExtractedField, ExtractionResult
from app.domain.parsed import Box, Line, Page, ParsedDoc, Table
from app.rag.chunking import MAX_TOKENS, chunk_document, count_tokens, is_heading, pack_lines

from .helpers import parsed_doc


def test_headings() -> None:
    assert is_heading("PAYMENT TERMS")
    assert is_heading("4. Exclusions")
    assert is_heading("Coverage:")
    assert not is_heading("Total 2,592.00")
    assert not is_heading("Overdue balances accrue 1.5% per month.")
    assert not is_heading("Alder Freight Inc.")


def test_sections_per_page_and_heading_carries_over() -> None:
    doc = parsed_doc(
        "policy.pdf",
        [
            ["HOME POLICY", "Policy number HP-88213-B", "COVERED EVENTS", "Sudden escape of water from a fixed pipe."],
            ["Damage from a slow leak over weeks is excluded.", "LIMITS", "Up to 10,000.00 per claim."],
        ],
    )
    chunks = chunk_document(doc)
    assert [(c.page_from, c.section, c.kind) for c in chunks] == [
        (1, "HOME POLICY", "text"),
        (1, "COVERED EVENTS", "text"),
        (2, "COVERED EVENTS", "text"),  # page 2 starts inside the section page 1 ended in
        (2, "LIMITS", "text"),
    ]
    assert all(c.page_from == c.page_to for c in chunks)  # a chunk never crosses a page
    assert chunks[1].text == "COVERED EVENTS\nSudden escape of water from a fixed pipe."


def test_long_section_is_packed_with_overlap() -> None:
    lines = [f"Clause {i} says the insured must report every loss within thirty days of discovery." for i in range(60)]
    groups = pack_lines(lines)
    assert len(groups) > 1
    assert all(sum(count_tokens(x) for x in g) <= MAX_TOKENS for g in groups)
    assert groups[1][0] == groups[0][-1]  # one line of overlap


def test_table_is_its_own_chunk_and_its_lines_are_not_repeated() -> None:
    box = Box(left=0.1, top=0.4, right=0.9, bottom=0.6)
    lines = [
        Line(page=1, number=1, text="INVOICE", box=Box(left=0.1, top=0.1, right=0.3, bottom=0.12)),
        Line(
            page=1, number=2, text="Linehaul 2 1,000.00 2,000.00", box=Box(left=0.1, top=0.45, right=0.9, bottom=0.47)
        ),
    ]
    table = Table(page=1, rows=[["Description", "Qty", "Amount"], ["Linehaul", "2", "2,000.00"]], box=box)
    doc = ParsedDoc(
        filename="a.pdf", file_type="pdf", pages=[Page(number=1, width=1, height=1, lines=lines)], tables=[table]
    )
    chunks = chunk_document(doc)
    assert [c.kind for c in chunks] == ["text", "table"]
    assert "Linehaul" not in chunks[0].text
    assert chunks[1].text == "Description | Qty | Amount\nLinehaul | 2 | 2,000.00"
    assert chunks[1].section == "Description | Qty | Amount"


def test_fields_chunk_lists_values_with_page_and_quote() -> None:
    doc = parsed_doc("a.pdf", [["Total 2,592.00"]])
    ext = ExtractionResult(
        doc_type="invoice",
        schema_version=1,
        fields=[
            ExtractedField(
                path="total", value=2592.0, confidence=0.9, evidence=Evidence(page=1, quote="Total 2,592.00")
            ),
            ExtractedField(path="line_items[0].amount", value=1.0, confidence=0.9),
            ExtractedField(path="po_number", value=None, confidence=0.0),
        ],
    )
    fields = chunk_document(doc, ext)[-1]
    assert fields.kind == "fields" and fields.section == "Invoice key values"
    assert fields.text == 'total: 2592.0 [p.1] "Total 2,592.00"'
    assert (fields.page_from, fields.page_to) == (1, 1)


def test_empty_document() -> None:
    assert chunk_document(ParsedDoc(filename="x.pdf", file_type="pdf")) == []

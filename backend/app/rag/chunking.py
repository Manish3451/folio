"""Document-aware chunking: cut a ParsedDoc into pieces that search can find and answers can cite.

Adapted from Continuity's token path (pack whole lines, carry one line of context), with three changes
for search over business documents:

    page 1 ─┬─ "PAYMENT TERMS"          heading  ──▶ starts a new section; becomes chunk.section
            ├─ "Net 30 from invoice..."  text     ──▶ kind "text", packed up to ~MAX_TOKENS
            ├─ [table rows]              table    ──▶ kind "table", one chunk per table (rows as "a | b | c")
            └─ ...
    extraction (optional)                         ──▶ kind "fields": the key values, each with its page
                                                      and quote, so "what is the total?" finds it

Why chunks never cross a page: every answer cites ONE page, and the citation check looks for the quote
on that page. Why a small overlap: a sentence cut at a chunk edge is still whole in one of the two chunks.

Token counts are approximate (words and punctuation), which is enough to stay well under the
embedding model's 512-token window.
"""

from __future__ import annotations

import re

from app.domain.extraction import ExtractionResult
from app.domain.parsed import Box, Line, ParsedDoc, Table
from app.domain.search import ChunkDraft
from app.verify.values import is_missing, label

MAX_TOKENS = 220  # per text chunk; bge-small reads up to 512
OVERLAP_LINES = 1  # lines repeated at the start of the next chunk in the same section
HEADING_MAX_WORDS = 8
_TOKEN = re.compile(r"\w+|[^\w\s]")
_NUMBERED = re.compile(r"^(\d+(\.\d+)*\.?|section \d+[.:]?|[ivx]+\.)\s+\S", re.IGNORECASE)


def count_tokens(text: str) -> int:
    """Rough token count: words and punctuation marks (real tokenizers split a little finer)."""
    return len(_TOKEN.findall(text))


def is_heading(text: str) -> bool:
    """A short line that names what follows: "PAYMENT TERMS", "4. Exclusions", "Coverage:".

    Lines with amounts or long sentences are content, not headings.
    """
    t = text.strip()
    words = t.split()
    if not words or len(words) > HEADING_MAX_WORDS or len(t) > 70:
        return False
    if sum(ch.isdigit() for ch in t) > 3 or (t.endswith((".", ",", ";")) and not _NUMBERED.match(t)):
        return False
    letters = [ch for ch in t if ch.isalpha()]
    if len(letters) < 3:
        return False
    if t.isupper() or _NUMBERED.match(t):
        return True
    return t.endswith(":") and len(words) <= 4


def _inside(line: Box | None, table: Box | None) -> bool:
    """Is the middle of a line inside a table's box? Then the table chunk already holds it."""
    if line is None or table is None:
        return False
    x, y = (line.left + line.right) / 2, (line.top + line.bottom) / 2
    return table.left <= x <= table.right and table.top <= y <= table.bottom


def table_text(table: Table) -> str:
    return "\n".join(" | ".join(cell.strip() for cell in row) for row in table.rows if any(c.strip() for c in row))


def _split_long(line: str) -> list[str]:
    """A single line longer than MAX_TOKENS is cut by words (rare: OCR of a paragraph with no breaks)."""
    words = line.split()
    step = max(1, MAX_TOKENS // 2)
    return [" ".join(words[i : i + step]) for i in range(0, len(words), step)] or [line]


def pack_lines(lines: list[str]) -> list[list[str]]:
    """Group lines into chunks of at most MAX_TOKENS, repeating OVERLAP_LINES lines between chunks."""
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for raw in lines:
        for line in _split_long(raw) if count_tokens(raw) > MAX_TOKENS else [raw]:
            n = count_tokens(line)
            if current and size + n > MAX_TOKENS:
                groups.append(current)
                current = current[-OVERLAP_LINES:] if OVERLAP_LINES else []
                size = sum(count_tokens(x) for x in current)
            current.append(line)
            size += n
    if current:
        groups.append(current)
    return groups


def _page_sections(lines: list[Line], section: str) -> tuple[list[tuple[str, list[str]]], str]:
    """Split a page's lines at headings. Returns (section, lines) pairs and the section the page ends in."""
    sections: list[tuple[str, list[str]]] = []
    current: list[str] = []
    for line in lines:
        text = line.text.strip()
        if not text:
            continue
        if is_heading(text):
            if current:
                sections.append((section, current))
            section, current = text.rstrip(":").strip(), [text]
        else:
            current.append(text)
    if current:
        sections.append((section, current))
    return sections, section


def text_chunks(doc: ParsedDoc) -> list[ChunkDraft]:
    """Text chunks per page and section; a heading carries over to the next page until a new one."""
    out: list[ChunkDraft] = []
    section = ""
    for page in doc.pages:
        tables = [t for t in doc.tables if t.page == page.number]
        lines = [ln for ln in page.lines if not any(_inside(ln.box, t.box) for t in tables)]
        sections, section = _page_sections(lines, section)
        for name, body in sections:
            for group in pack_lines(body):
                out.append(
                    ChunkDraft(
                        page_from=page.number, page_to=page.number, kind="text", text="\n".join(group), section=name
                    )
                )
    return out


def table_chunks(doc: ParsedDoc) -> list[ChunkDraft]:
    out = []
    for table in doc.tables:
        text = table_text(table)
        if text:
            header = " | ".join(c.strip() for c in table.rows[0]) if table.rows else ""
            out.append(ChunkDraft(page_from=table.page, page_to=table.page, kind="table", text=text, section=header))
    return out


def fields_text(extraction: ExtractionResult) -> tuple[str, list[int]]:
    """One line per top-level value: 'total: 2592.0 [p.1] "Total 2,592.00"'.

    The [p.N] "quote" part lets the answer step cite the real words on the real page.
    Table cells are left to the table chunk.
    """
    lines, pages = [], []
    for f in extraction.fields:
        if "[" in f.path or "." in f.path or is_missing(f.value):
            continue
        line = f"{label(f.path)}: {f.value}"
        if f.evidence:
            line += f' [p.{f.evidence.page}] "{f.evidence.quote}"'
            pages.append(f.evidence.page)
        lines.append(line)
    return "\n".join(lines), pages


def fields_chunk(doc: ParsedDoc, extraction: ExtractionResult) -> ChunkDraft | None:
    text, pages = fields_text(extraction)
    if not text:
        return None
    first, last = (min(pages), max(pages)) if pages else (1, max(1, len(doc.pages)))
    title = f"{label(extraction.doc_type).capitalize()} key values"
    return ChunkDraft(page_from=first, page_to=last, kind="fields", text=text, section=title)


def chunk_document(doc: ParsedDoc, extraction: ExtractionResult | None = None) -> list[ChunkDraft]:
    """All chunks of a document: text per page/section, one per table, and one with the key values."""
    chunks = text_chunks(doc) + table_chunks(doc)
    summary = fields_chunk(doc, extraction) if extraction else None
    return chunks + ([summary] if summary else [])

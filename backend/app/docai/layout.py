"""Layout: turn loose pieces of text with positions into reading-order Lines.

Both readers use this, so text-layer PDFs and OCR scans come out in the SAME shape:

    pieces (glyphs from the PDF text layer, or word boxes from OCR), any order
        │ 1. rows      pieces whose vertical middles are within half a line height → one row
        │ 2. order     rows top to bottom, pieces in a row left to right
        │ 3. segments  inside a row, a small gap is a space; a WIDE gap (about a word or more)
        │              starts a new Line on the same row
        ▼
    "Invoice number:"  "INV-1042"          ← two Lines, same row, each with its own box
    "Widget, blue"  "2"  "10.00"  "20.00"  ← four Lines: one per table cell

Why split at wide gaps: a table cell or a right-aligned value then has its OWN box, so evidence
can point at exactly the number, and the table reader can line cells up with header columns.
`rows()` groups a page's Lines back into rows when a caller wants the whole row.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from app.domain.parsed import Box, Line, Page

ROW_TOLERANCE = 0.5  # share of the line height two middles may differ by and still be one row
SEGMENT_GAP = 0.8  # a gap wider than this many line heights starts a new Line
GLYPH_SPACE_GAP = 0.1  # between single glyphs: a gap wider than this many line heights is a space
GLYPH_COLUMN_GAP = 0.45  # ... and wider than this is two spaces (a small column gap, kept visible)


@dataclass
class Piece:
    """One glyph or one OCR box. Units are the source's own (points or pixels), top-left origin."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: float = 1.0

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


def group_rows(pieces: list[Piece]) -> list[list[Piece]]:
    """Reading order: top to bottom, and within a row left to right."""
    if not pieces:
        return []
    line_height = median(p.height for p in pieces) or 1.0
    rows: list[list[Piece]] = []
    row_middle = 0.0
    for p in sorted(pieces, key=lambda p: p.middle):
        if rows and abs(p.middle - row_middle) <= ROW_TOLERANCE * line_height:
            rows[-1].append(p)
            row_middle = sum(x.middle for x in rows[-1]) / len(rows[-1])
        else:
            rows.append([p])
            row_middle = p.middle
    return [sorted(r, key=lambda p: p.left) for r in rows]


def split_segments(row: list[Piece]) -> list[list[Piece]]:
    """Cut one row (sorted left to right) at wide gaps."""
    height = median(p.height for p in row) or 1.0
    segments = [[row[0]]]
    for prev, p in zip(row, row[1:], strict=False):
        if p.left - prev.right > SEGMENT_GAP * height:
            segments.append([p])
        else:
            segments[-1].append(p)
    return segments


def segment_text(segment: list[Piece], glyphs: bool) -> str:
    """Join a segment's pieces. Glyphs touch inside a word, so only a visible gap becomes a space."""
    if not glyphs:
        return " ".join(p.text for p in segment)
    height = median(p.height for p in segment) or 1.0
    text = segment[0].text
    for prev, p in zip(segment, segment[1:], strict=False):
        gap = p.left - prev.right
        text += ("  " if gap > GLYPH_COLUMN_GAP * height else " " if gap > GLYPH_SPACE_GAP * height else "") + p.text
    return text


def build_lines(pieces: list[Piece], page: int, *, glyphs: bool) -> list[Line]:
    """Pieces → reading-order Lines. Boxes stay in the source's units; see `normalize`."""
    lines: list[Line] = []
    for row in group_rows(pieces):
        for segment in split_segments(row):
            text = segment_text(segment, glyphs).strip()
            if not text:
                continue
            box = Box(
                left=min(p.left for p in segment),
                top=min(p.top for p in segment),
                right=max(p.right for p in segment),
                bottom=max(p.bottom for p in segment),
            )
            confidence = round(min(p.confidence for p in segment), 3)  # as weak as its weakest piece
            lines.append(Line(page=page, number=len(lines) + 1, text=text, confidence=confidence, box=box))
    return lines


def normalize(lines: list[Line], width: float, height: float) -> list[Line]:
    """Boxes in points/pixels → fractions of the page (0..1), so a viewer can draw them at any size."""
    out = []
    for line in lines:
        box = line.box
        if box is not None:
            box = Box(
                left=_clip(box.left / width),
                top=_clip(box.top / height),
                right=_clip(box.right / width),
                bottom=_clip(box.bottom / height),
            )
        out.append(line.model_copy(update={"box": box}))
    return out


def _clip(v: float) -> float:
    return round(min(max(v, 0.0), 1.0), 5)


def rows(page: Page) -> list[list[Line]]:
    """A page's Lines grouped back into visual rows (lines without a box are a row each)."""
    out: list[list[Line]] = []
    for line in page.lines:
        if line.box is None:
            out.append([line])
            continue
        box = line.box
        middle, height = (box.top + box.bottom) / 2, box.bottom - box.top
        last = out[-1][-1].box if out and out[-1][-1].box is not None else None
        if last is not None and abs(middle - (last.top + last.bottom) / 2) <= ROW_TOLERANCE * max(
            height, last.bottom - last.top
        ):
            out[-1].append(line)
        else:
            out.append([line])
    return out


def same_row(a: Line, b: Line) -> bool:
    if a.box is None or b.box is None:
        return False
    ma, mb = (a.box.top + a.box.bottom) / 2, (b.box.top + b.box.bottom) / 2
    return abs(ma - mb) <= ROW_TOLERANCE * max(a.box.bottom - a.box.top, b.box.bottom - b.box.top)


def x_overlap(a: Box, b: Box) -> float:
    """How much two boxes overlap horizontally (in page fractions, 0 = not at all)."""
    return max(0.0, min(a.right, b.right) - max(a.left, b.left))

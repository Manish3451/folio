"""ParsedDoc: the ONE shape every page reader returns (plain text, OCR or vision model).

    pypdf text layer ─┐
    RapidOCR         ─┼──▶ ParsedDoc ──▶ classify ──▶ extract ──▶ verify
    vision LLM       ─┘          └──▶ chunk ──▶ search / ask

Every line keeps its page, confidence and box, so any later step can point back to WHERE a
value came from. Boxes are fractions of the page (0..1), so the viewer can draw them over a
page image of any size.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Strategy = Literal["text", "ocr", "vlm"]


class Box(BaseModel):
    """Bounding box as fractions of the page width/height, top-left origin, after de-skew."""

    left: float
    top: float
    right: float
    bottom: float

    def union(self, other: Box) -> Box:
        return Box(
            left=min(self.left, other.left),
            top=min(self.top, other.top),
            right=max(self.right, other.right),
            bottom=max(self.bottom, other.bottom),
        )


class Line(BaseModel):
    page: int  # 1-based
    number: int  # 1-based, reading order within the page
    text: str
    confidence: float = 1.0  # 1.0 for a native text layer
    box: Box | None = None


class Page(BaseModel):
    number: int  # 1-based
    width: float  # in points for PDFs, pixels for images; only the ratio matters to the viewer
    height: float
    angle: float = 0.0  # tilt that was corrected, degrees
    strategy: Strategy = "text"
    strategy_reason: str = ""  # one sentence a person can read: why this reader was picked
    mean_confidence: float = 1.0
    low_quality: bool = False  # OCR was poor and no better reader was allowed
    lines: list[Line] = Field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class Table(BaseModel):
    """Rows of cells, first row = header, as found on one page."""

    page: int
    rows: list[list[str]]
    box: Box | None = None


class ParsedDoc(BaseModel):
    filename: str
    file_type: Literal["pdf", "image"]
    pages: list[Page] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    cost_usd: float = 0.0  # vision model spend while reading, 0 on the free path

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)

    def page(self, number: int) -> Page | None:
        return next((p for p in self.pages if p.number == number), None)

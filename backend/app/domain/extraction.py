"""What classification and extraction hand to verification and the database.

No value without proof: every ExtractedField carries Evidence (page + box + quote). A value whose
quote cannot be found on its page is moved to `dropped`, never silently kept.

    path examples:  "total"   "issue_date"   "line_items[2].amount"
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.parsed import Box

FieldSource = Literal["rules", "table", "llm", "vlm", "human"]
Pipeline = Literal["rules", "rules+llm", "vlm+llm", "router"]


class Classification(BaseModel):
    doc_type: str  # a DocSchema.doc_type, or "unknown"
    confidence: float  # 0..1
    method: Literal["keywords", "llm"] = "keywords"
    scores: dict[str, float] = Field(default_factory=dict)  # every candidate type's score, for the UI
    reason: str = ""  # one readable sentence


class Evidence(BaseModel):
    page: int
    box: Box | None = None
    quote: str  # the exact text on the page that holds the value
    line_numbers: list[int] = Field(default_factory=list)
    ocr_confidence: float = 1.0  # lowest confidence of the lines the quote came from


class ExtractedField(BaseModel):
    path: str
    value: Any  # JSON-safe: str, float, int, bool, ISO date string, or None
    confidence: float  # 0..1, how sure the extractor is
    evidence: Evidence | None = None
    source: FieldSource = "rules"


class DroppedValue(BaseModel):
    """A proposed value thrown away because its proof did not hold up."""

    path: str
    value: Any
    quote: str
    reason: str


class ExtractionResult(BaseModel):
    doc_type: str
    schema_version: int
    pipeline: Pipeline = "rules"
    data: dict[str, Any] = Field(default_factory=dict)  # nested JSON shaped like the schema
    fields: list[ExtractedField] = Field(default_factory=list)
    dropped: list[DroppedValue] = Field(default_factory=list)
    valid: bool = False  # data validated against the schema's Pydantic model
    validation_errors: list[str] = Field(default_factory=list)
    cost_usd: float = 0.0
    warnings: list[str] = Field(default_factory=list)

    def get(self, path: str) -> ExtractedField | None:
        return next((f for f in self.fields if f.path == path), None)

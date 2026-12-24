"""Verification types: AI reads, code decides.

    ExtractionResult + ParsedDoc + rules ──▶ run_checks() ──▶ [CheckResult, ...] ──▶ decide() ──▶ Decision
                                                                                     done | needs_review

A document is `done` only when every BLOCKING check passed. Each failed blocking check adds a short
reason label ("arithmetic", "missing field", "low confidence", ...) that the review queue groups by.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

CheckStatus = Literal["pass", "fail", "warn"]
RuleKind = Literal["schema", "required", "arithmetic", "evidence", "confidence", "business", "cross_document"]

# Reason labels shown in the review queue filters. Every failing blocking check maps to one.
ReviewReason = Literal[
    "arithmetic",
    "missing field",
    "low confidence",
    "unknown type",
    "schema",
    "evidence",
    "duplicate",
    "business rule",
    "case mismatch",
    "low quality page",
]


class CheckResult(BaseModel):
    name: str  # rule name, e.g. "arithmetic.total"
    kind: RuleKind
    status: CheckStatus
    blocking: bool
    message: str  # one sentence with the numbers, e.g. "2,400.00 + 192.00 = 2,592.00, but total is 2,952.00"
    reason: ReviewReason | None = None  # set when status == "fail"
    field_paths: list[str] = Field(default_factory=list)
    expected: Any = None  # the value the check computed, when there is one (offered as a correction)


class RuleConfig(BaseModel):
    """One row of the `rules` table, as the verification engine sees it."""

    name: str
    doc_type: str  # or "case" for cross-document rules
    kind: RuleKind
    check: str  # which implementation in app/verify runs it, e.g. "sum_equals", "not_future"
    params: dict[str, Any] = Field(default_factory=dict)
    blocking: bool = True
    enabled: bool = True
    description: str = ""


@dataclass
class VerifyContext:
    """Things a check may need that are not in the document itself."""

    today: date
    # (vendor_name, invoice_number) -> id of an earlier document with the same pair, or None
    find_duplicate: Callable[[dict[str, Any]], str | None] = lambda data: None
    low_quality_pages: set[int] = field(default_factory=set)


class Decision(BaseModel):
    status: Literal["done", "needs_review"]
    reasons: list[ReviewReason] = Field(default_factory=list)

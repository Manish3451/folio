"""The check registry: every check implementation registers itself with a decorator.

    @register("sum_fields", kind="arithmetic", reason="arithmetic", title=..., params_schema=...)
    def sum_fields(c: CheckInput) -> list[Outcome]: ...

    rules table row                      registry                 result
    name="arithmetic.total"  ──check──▶  "sum_fields" ──runs──▶  Outcome(status, message, expected)
    params={"parts": [...]}               (pure function)

Why a registry: a rule in the database names its check by a string, so admins can add rules for
any document type without code. The registry is also what the rules editor lists (catalog.py), with
a JSON Schema of each check's params so the UI can draw a form for it.

A check returns Outcomes (status + message + numbers); the engine turns them into CheckResults by
adding the rule's name, kind and blocking flag. Most checks return one Outcome; a check may return
one per review reason (confidence: "low confidence" and "low quality page").
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.domain.checks import CheckStatus, ReviewReason, RuleKind, VerifyContext
from app.domain.extraction import ExtractionResult
from app.domain.parsed import ParsedDoc
from app.domain.schema import DocSchema


@dataclass(frozen=True)
class CheckInput:
    """Everything a document check may look at. Checks never touch the database."""

    doc: ParsedDoc
    extraction: ExtractionResult
    schema: DocSchema
    ctx: VerifyContext
    params: dict[str, Any]


@dataclass
class Outcome:
    status: CheckStatus
    message: str
    field_paths: list[str] = field(default_factory=list)
    expected: Any = None  # the value the check computed, offered to the reviewer as a correction
    reason: ReviewReason | None = None  # overrides the check's default reason


CheckFn = Callable[[CheckInput], list[Outcome]]


@dataclass(frozen=True)
class CheckSpec:
    check: str
    kind: RuleKind
    reason: ReviewReason  # what the review queue shows when this check fails
    title: str
    description: str
    params_schema: dict[str, Any]
    doc_types: list[str]
    fn: Callable[..., list[Outcome]]


REGISTRY: dict[str, CheckSpec] = {}


def register(
    check: str,
    *,
    kind: RuleKind,
    reason: ReviewReason,
    title: str,
    description: str,
    params: dict[str, Any] | None = None,
    required: list[str] | None = None,
    doc_types: list[str] | None = None,
) -> Callable[[Callable[..., list[Outcome]]], Callable[..., list[Outcome]]]:
    """Add a check to REGISTRY. `params` are JSON Schema properties; the object wrapper is added here."""

    def wrap(fn: Callable[..., list[Outcome]]) -> Callable[..., list[Outcome]]:
        if check in REGISTRY:
            raise ValueError(f"check {check!r} registered twice")
        schema: dict[str, Any] = {
            "type": "object",
            "properties": params or {},
            "required": required or [],
            "additionalProperties": False,
        }
        REGISTRY[check] = CheckSpec(check, kind, reason, title, description, schema, doc_types or ["*"], fn)
        return fn

    return wrap


# Reusable JSON Schema pieces, so every form field looks the same in the rules editor.
def field_param(description: str, default: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "string", "title": "Field", "description": description}
    if default is not None:
        out["default"] = default
    return out


def fields_param(description: str, default: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "array", "items": {"type": "string"}, "title": "Fields", "description": description}
    if default is not None:
        out["default"] = default
    return out


def number_param(title: str, description: str, default: float | None = None, minimum: float | None = None) -> dict:
    out: dict[str, Any] = {"type": "number", "title": title, "description": description}
    if default is not None:
        out["default"] = default
    if minimum is not None:
        out["minimum"] = minimum
    return out


TOLERANCE = number_param("Tolerance", "Largest difference still treated as equal (rounding).", 0.01, 0)

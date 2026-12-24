"""The verification engine: AI reads, code decides.

    rules (enabled, this doc type)
        │  for each rule: REGISTRY[rule.check](CheckInput) ──▶ [Outcome]
        ▼
    [CheckResult]  name, kind, status, blocking, message, reason, expected
        │
        ▼
    decide() ──▶ done            every blocking check passed (warns are advice only)
             └─▶ needs_review    with the reasons: ["arithmetic", "missing field", ...]

Two rules about failure:
    - a failing NON-blocking rule is reported as "warn" (advice, it never stops a document);
    - a check that cannot run (missing value, bad params, a bug) gives "warn", never a crash,
      so one broken rule an admin wrote cannot stop the whole pipeline.
"""

from __future__ import annotations

import app.verify.checks  # noqa: F401  (importing registers every check)
from app.domain.checks import CheckResult, Decision, ReviewReason, RuleConfig, VerifyContext
from app.domain.extraction import Classification, ExtractionResult
from app.domain.parsed import ParsedDoc
from app.domain.schema import UNKNOWN_TYPE, DocSchema
from app.verify.registry import REGISTRY, CheckInput, CheckSpec, Outcome


def to_result(rule: RuleConfig, spec: CheckSpec | None, outcome: Outcome) -> CheckResult:
    """Outcome + the rule that ran it = one CheckResult row."""
    status = outcome.status
    if status == "fail" and not rule.blocking:
        status = "warn"
    reason = (outcome.reason or (spec.reason if spec else None)) if status == "fail" else None
    return CheckResult(
        name=rule.name,
        kind=rule.kind,
        status=status,
        blocking=rule.blocking,
        message=outcome.message,
        reason=reason,
        field_paths=outcome.field_paths,
        expected=outcome.expected,
    )


def run_rule(rule: RuleConfig, inp: CheckInput) -> list[CheckResult]:
    """Run one rule; anything that goes wrong becomes a readable warn instead of an exception."""
    spec = REGISTRY.get(rule.check)
    if spec is None or spec.kind == "cross_document":
        return [to_result(rule, None, Outcome("warn", f"Rule {rule.name} uses an unknown check {rule.check!r}."))]
    try:
        outcomes = spec.fn(inp)
    except Exception as e:  # a bad param or an unexpected value must not stop the pipeline
        outcomes = [Outcome("warn", f"Rule {rule.name} could not run: {type(e).__name__}: {e}.")]
    return [to_result(rule, spec, o) for o in outcomes]


def applies(rule: RuleConfig, doc_type: str) -> bool:
    return rule.enabled and rule.doc_type in (doc_type, "*")


def run_checks(
    doc: ParsedDoc,
    extraction: ExtractionResult,
    schema: DocSchema,
    rules: list[RuleConfig],
    ctx: VerifyContext,
) -> list[CheckResult]:
    """Every enabled rule for this document type, in the order given."""
    out: list[CheckResult] = []
    for rule in rules:
        if applies(rule, schema.doc_type):
            out.extend(run_rule(rule, CheckInput(doc, extraction, schema, ctx, rule.params)))
    return out


def decide(checks: list[CheckResult], classification: Classification) -> Decision:
    """done only when the type is known and every blocking check passed; else the reasons, once each."""
    reasons: list[ReviewReason] = []
    if classification.doc_type == UNKNOWN_TYPE:
        reasons.append("unknown type")
    for c in checks:
        if c.status == "fail" and c.blocking:
            reason: ReviewReason = c.reason or "business rule"
            if reason not in reasons:
                reasons.append(reason)
    return Decision(status="needs_review" if reasons else "done", reasons=reasons)

"""The engine: only enabled rules for the doc type run, non-blocking fails become warns, decide() reasons."""

from __future__ import annotations

from app.domain.checks import CheckResult, RuleConfig, VerifyContext
from app.domain.extraction import Classification
from app.verify.catalog import default_rules
from app.verify.engine import decide, run_checks

from .helpers import INVOICE_SCHEMA, TODAY, extraction, parsed

KNOWN = Classification(doc_type="invoice", confidence=0.9)


def _run(ext=None, rules=None, ctx=None) -> list[CheckResult]:
    return run_checks(
        parsed(),
        ext or extraction(),
        INVOICE_SCHEMA,
        default_rules("invoice") if rules is None else rules,
        ctx or VerifyContext(today=TODAY),
    )


def test_clean_invoice_is_done() -> None:
    checks = _run()
    by_name = {c.name: c for c in checks}
    assert "vendor.approved" not in by_name and "total.limit" not in by_name  # disabled by default
    assert all(c.status == "pass" for c in checks), [c for c in checks if c.status != "pass"]
    assert decide(checks, KNOWN).status == "done"


def test_wrong_total_goes_to_review_with_arithmetic() -> None:
    ext = extraction({"total": 2952.0}, quotes={"total": "Total 2,952.00"})
    doc_lines = parsed().pages[0].lines
    doc_lines[-1].text = "Total 2,952.00"
    checks = run_checks(
        parsed([ln.text for ln in doc_lines]), ext, INVOICE_SCHEMA, default_rules("invoice"), VerifyContext(today=TODAY)
    )
    total = next(c for c in checks if c.name == "arithmetic.total")
    assert total.status == "fail" and total.reason == "arithmetic" and total.expected == 2592.0
    decision = decide(checks, KNOWN)
    assert decision.status == "needs_review" and decision.reasons == ["arithmetic"]


def test_non_blocking_fail_is_a_warn_and_does_not_block() -> None:
    checks = _run(
        extraction(
            {"issue_date": "2027-03-01", "due_date": "2027-04-01"}, quotes={"issue_date": "Invoice date: 2026-11-14"}
        )
    )
    future = next(c for c in checks if c.name == "dates.not_future")
    assert future.status == "warn" and future.blocking is False and future.reason is None
    assert "warn" in {c.status for c in checks}
    assert "business rule" not in decide(checks, KNOWN).reasons


def test_only_enabled_rules_of_this_type_run() -> None:
    rules = [
        RuleConfig(name="a", doc_type="invoice", kind="schema", check="schema"),
        RuleConfig(name="b", doc_type="invoice", kind="schema", check="schema", enabled=False),
        RuleConfig(name="c", doc_type="policy", kind="schema", check="schema"),
        RuleConfig(name="d", doc_type="*", kind="schema", check="schema"),
    ]
    assert [c.name for c in _run(rules=rules)] == ["a", "d"]


def test_unknown_check_and_crashing_params_warn_instead_of_raising() -> None:
    rules = [
        RuleConfig(name="x", doc_type="invoice", kind="business", check="no_such_check"),
        RuleConfig(
            name="y", doc_type="invoice", kind="business", check="in_range", params={"field": "total", "max": "lots"}
        ),
        RuleConfig(name="z", doc_type="invoice", kind="cross_document", check="claimant_match"),
    ]
    checks = _run(rules=rules)
    assert [c.status for c in checks] == ["warn", "warn", "warn"]
    assert "unknown check" in checks[0].message and "could not run" in checks[1].message


def test_enabled_limit_rule_blocks() -> None:
    rules = [r.model_copy(update={"enabled": True}) if r.name == "total.limit" else r for r in default_rules("invoice")]
    rules = [
        r.model_copy(update={"params": {"field": "total", "max": 1000}}) if r.name == "total.limit" else r
        for r in rules
    ]
    decision = decide(_run(rules=rules), KNOWN)
    assert decision.reasons == ["business rule"]


def test_decide_unknown_type_and_reason_order() -> None:
    unknown = Classification(doc_type="unknown", confidence=0.2)
    assert decide([], unknown).model_dump() == {"status": "needs_review", "reasons": ["unknown type"]}
    checks = [
        CheckResult(name="r", kind="required", status="fail", blocking=True, message="m", reason="missing field"),
        CheckResult(name="a", kind="arithmetic", status="fail", blocking=True, message="m", reason="arithmetic"),
        CheckResult(name="a2", kind="arithmetic", status="fail", blocking=True, message="m", reason="arithmetic"),
        CheckResult(name="w", kind="business", status="warn", blocking=True, message="m"),
        CheckResult(name="n", kind="business", status="fail", blocking=False, message="m", reason="business rule"),
    ]
    assert decide(checks, KNOWN).reasons == ["missing field", "arithmetic"]
    assert decide(checks, unknown).reasons == ["unknown type", "missing field", "arithmetic"]

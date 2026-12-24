"""Cross-document checks on a hand-built insurance claim (the case.html mockup numbers)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.domain.extraction import Evidence, ExtractedField
from app.verify.case import CaseDoc, case_facts, run_case_checks, same_person
from app.verify.catalog import default_rules

RULES = default_rules("case")


def doc(doc_type: str, filename: str, data: dict[str, Any], page: int = 1) -> CaseDoc:
    fields = [
        ExtractedField(path=k, value=v, confidence=0.9, evidence=Evidence(page=page, quote=str(v)))
        for k, v in data.items()
    ]
    return CaseDoc(document_id=uuid.uuid4(), filename=filename, doc_type=doc_type, data=data, fields=fields)


def claim_case(**changes: dict[str, Any]) -> list[CaseDoc]:
    claim = {
        "claim_number": "CLM-2026-0418",
        "policy_number": "HP-88213-B",
        "claimant_name": "Daniel Ferreira",
        "incident_date": "2026-11-14",
        "claimed_amount": 6980.0,
    }
    policy = {
        "policy_number": "HP-88213-B",
        "policyholder_name": "Mr. Daniel Ferreira",
        "period_start": "2026-03-01",
        "period_end": "2027-02-28",
        "coverage_limit": 10000.0,
    }
    claim.update(changes.get("claim", {}))
    policy.update(changes.get("policy", {}))
    return [
        doc("claim_form", "claim_form_0418.pdf", claim),
        doc("policy", "policy_HP-88213-B.pdf", policy, page=2),
        doc("invoice", "plumber_invoice.pdf", {"total": 1180.0, "policy_number": "HP-88213-B"}),
        doc("invoice", "flooring_invoice.pdf", {"total": 5800.0}),
    ]


def by_name(docs: list[CaseDoc]):
    return {c.name: c for c in run_case_checks(docs, RULES)}


def test_consistent_case_passes_everything() -> None:
    checks = by_name(claim_case())
    assert set(checks) == {r.name for r in RULES}
    assert all(c.status == "pass" for c in checks.values()), checks
    assert checks["case.policy_number_match"].message == (
        "Same policy number: HP-88213-B on claim form p.1, HP-88213-B on policy p.2, "
        "HP-88213-B on plumber_invoice.pdf p.1."
    )
    assert checks["case.incident_in_period"].message == (
        "14 Nov 2026 is within 1 Mar 2026 to 28 Feb 2027 (policy p.2)."
    )


def test_mismatched_policy_number_is_caught() -> None:
    check = by_name(claim_case(claim={"policy_number": "HP-88231-B"}))["case.policy_number_match"]
    assert check.status == "fail" and check.reason == "case mismatch" and check.kind == "cross_document"
    assert "HP-88231-B on claim form p.1" in check.message and check.expected == "HP-88213-B"


def test_policy_number_formatting_does_not_matter() -> None:
    assert by_name(claim_case(claim={"policy_number": "hp 88213 b"}))["case.policy_number_match"].status == "pass"


def test_claimed_not_equal_invoices_is_caught() -> None:
    check = by_name(claim_case(claim={"claimed_amount": 6450.0}))["case.claimed_equals_invoices"]
    assert check.status == "fail" and check.expected == 6980.0
    assert check.message == "Claim form p.1 says 6,450.00; invoices add up to 1,180.00 + 5,800.00 = 6,980.00."


def test_incident_outside_period_and_over_limit() -> None:
    checks = by_name(claim_case(claim={"incident_date": "2027-03-02", "claimed_amount": 12000.0}))
    assert checks["case.incident_in_period"].status == "fail"
    assert "outside 1 Mar 2026 to 28 Feb 2027" in checks["case.incident_in_period"].message
    limit = checks["case.within_limit"]
    assert limit.status == "fail" and limit.message == (
        "Claimed 12,000.00 is above the coverage limit 10,000.00 (policy p.2)."
    )


def test_claimant_mismatch() -> None:
    check = by_name(claim_case(claim={"claimant_name": "Maria Okafor"}))["case.claimant_match"]
    assert check.status == "fail" and check.expected == "Mr. Daniel Ferreira"


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("Daniel Ferreira", "FERREIRA, Daniel", True),
        ("Daniel Ferreira", "Dr. Daniel Ferriera", True),  # typo
        ("D. Ferreira", "Daniel Ferreira", True),  # initial
        ("Daniel Ferreira", "Diana Ferreira", False),
        ("Daniel Ferreira", "", False),
    ],
)
def test_same_person(a: str, b: str, same: bool) -> None:
    assert same_person(a, b) is same


def test_missing_documents_warn_never_crash() -> None:
    only_claim = claim_case()[:1]
    checks = run_case_checks(only_claim, RULES)
    assert [c.status for c in checks] == ["warn"] * 5
    assert all(c.status == "warn" for c in run_case_checks([], RULES))


def test_disabled_and_non_case_rules_are_skipped() -> None:
    rules = [r.model_copy(update={"enabled": r.name != "case.within_limit"}) for r in RULES]
    rules += default_rules("invoice")
    names = [c.name for c in run_case_checks(claim_case(), rules)]
    assert names == [r.name for r in RULES if r.name != "case.within_limit"]


def test_case_facts_cite_their_documents() -> None:
    docs = claim_case()
    facts = case_facts(docs)
    assert facts["claimant"]["value"] == "Daniel Ferreira"
    assert facts["claimant"]["sources"][0]["filename"] == "claim_form_0418.pdf"
    assert facts["policy_number"]["sources"][0]["doc_type"] == "policy"
    assert facts["coverage_limit"] == {
        "value": 10000.0,
        "sources": [
            {
                "document_id": str(docs[1].document_id),
                "filename": "policy_HP-88213-B.pdf",
                "doc_type": "policy",
                "page": 2,
            }
        ],
    }
    assert facts["invoices_total"]["value"] == 6980.0 and len(facts["invoices_total"]["sources"]) == 2
    assert case_facts([])["claimed_amount"] == {"value": None, "sources": []}

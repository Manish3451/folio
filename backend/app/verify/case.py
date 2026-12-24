"""Cross-document checks for a case (e.g. one insurance claim = claim form + policy + invoices).

Each document was already checked on its own. These checks compare documents with each other:

    claim form ─┬─ policy_number ══ policy.policy_number ══ invoices' policy_number   policy_number_match
                ├─ claimant_name ≈≈ policy.policyholder_name (fuzzy)                  claimant_match
                ├─ incident_date ∈ [policy.period_start, policy.period_end]           incident_in_period
                └─ claimed_amount = Σ invoice.total                                   claimed_equals_invoices
                   claimed_amount <= policy.coverage_limit                            within_limit

Every message says which document and page each number came from, like
    "claim form p.1 says 6,450.00; invoices add up to 1,180.00 + 5,800.00 = 6,980.00"
so the reviewer can open the right page. A missing document or value gives "warn", never a crash.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from app.domain.checks import CheckResult, RuleConfig
from app.domain.extraction import ExtractedField
from app.verify.engine import to_result
from app.verify.registry import REGISTRY, TOLERANCE, Outcome, number_param, register
from app.verify.values import get_path, is_missing, money, nice_date, to_date, to_number

TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "mx"}


@dataclass
class CaseDoc:
    document_id: uuid.UUID
    filename: str
    doc_type: str
    data: dict[str, Any]
    fields: list[ExtractedField] = field(default_factory=list)

    def value(self, path: str) -> Any:
        return get_path(self.data, path)

    def page(self, path: str) -> int | None:
        found = next((f for f in self.fields if f.path == path), None)
        return found.evidence.page if found and found.evidence else None


@dataclass(frozen=True)
class CaseInput:
    docs: list[CaseDoc]
    params: dict[str, Any]


# ---------- finding facts ----------


def _of_type(docs: list[CaseDoc], doc_type: str) -> list[CaseDoc]:
    return [d for d in docs if d.doc_type == doc_type]


def _first_with(docs: list[CaseDoc], doc_type: str, path: str) -> CaseDoc | None:
    """The first document of a type that has a value for `path`."""
    return next((d for d in _of_type(docs, doc_type) if not is_missing(d.value(path))), None)


def where(doc: CaseDoc, path: str, docs: list[CaseDoc]) -> str:
    """ "claim form p.1" when the type is unique in the case, else "plumber_invoice.pdf p.1"."""
    unique = len(_of_type(docs, doc.doc_type)) == 1
    name = doc.doc_type.replace("_", " ") if unique else doc.filename
    page = doc.page(path)
    return f"{name} p.{page}" if page else name


def _source(doc: CaseDoc, path: str) -> dict[str, Any]:
    return {
        "document_id": str(doc.document_id),
        "filename": doc.filename,
        "doc_type": doc.doc_type,
        "page": doc.page(path),
    }


def _fact(doc: CaseDoc | None, path: str) -> dict[str, Any]:
    if doc is None:
        return {"value": None, "sources": []}
    return {"value": doc.value(path), "sources": [_source(doc, path)]}


def _invoices(docs: list[CaseDoc]) -> list[tuple[CaseDoc, float]]:
    """Invoices in the case with a readable total."""
    out = []
    for d in _of_type(docs, "invoice"):
        total = to_number(d.value("total"))
        if total is not None:
            out.append((d, total))
    return out


def case_facts(docs: list[CaseDoc]) -> dict[str, Any]:
    """The key facts of a case, each with the document (and page) it came from, for the case page."""
    claim = _first_with(docs, "claim_form", "claimant_name")
    invoices = _invoices(docs)
    return {
        "claimant": _fact(claim, "claimant_name"),
        "policy_number": _fact(
            _first_with(docs, "policy", "policy_number") or _first_with(docs, "claim_form", "policy_number"),
            "policy_number",
        ),
        "incident_date": _fact(_first_with(docs, "claim_form", "incident_date"), "incident_date"),
        "claimed_amount": _fact(_first_with(docs, "claim_form", "claimed_amount"), "claimed_amount"),
        "invoices_total": {
            "value": round(sum(t for _, t in invoices), 2) if invoices else None,
            "sources": [_source(d, "total") for d, _ in invoices],
        },
        "coverage_limit": _fact(_first_with(docs, "policy", "coverage_limit"), "coverage_limit"),
    }


# ---------- names ----------


def normalise_person(name: str) -> list[str]:
    """ "Ferreira, Mr. Daniel" -> ["daniel", "ferreira"]: order, case, titles and punctuation ignored."""
    words = [w for w in re.findall(r"[a-z]+", name.lower()) if w not in TITLES]
    return sorted(words)


def _initials_match(a: list[str], b: list[str]) -> bool:
    """ "D Ferreira" vs "Daniel Ferreira": same words, where a single letter may stand for a word."""
    if len(a) != len(b):
        return False
    rest_a = [w for w in a if len(w) > 1]
    rest_b = [w for w in b if len(w) > 1]
    initials_a = sorted(w[0] for w in a)
    initials_b = sorted(w[0] for w in b)
    shorter, longer = sorted((rest_a, rest_b), key=len)
    return initials_a == initials_b and all(w in longer for w in shorter)


def same_person(a: str, b: str, min_similarity: float = 0.85) -> bool:
    x, y = normalise_person(a), normalise_person(b)
    if not x or not y:
        return False
    if x == y or _initials_match(x, y):
        return True
    return SequenceMatcher(None, " ".join(x), " ".join(y)).ratio() >= min_similarity


# ---------- the checks ----------


def _policy_key(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


@register(
    "policy_number_match",
    kind="cross_document",
    reason="case mismatch",
    title="Same policy number on every document",
    description="Every document in the case that has a policy number shows the same one.",
    doc_types=["case"],
)
def policy_number_match(c: CaseInput) -> list[Outcome]:
    having = [d for d in c.docs if not is_missing(d.value("policy_number"))]
    if len(having) < 2:
        count = "No document has" if not having else "Only one document has"
        return [Outcome("warn", f"{count} a policy number, so there is nothing to compare.")]
    seen = ", ".join(f"{d.value('policy_number')} on {where(d, 'policy_number', c.docs)}" for d in having)
    if len({_policy_key(d.value("policy_number")) for d in having}) == 1:
        return [Outcome("pass", f"Same policy number: {seen}.")]
    policy = _first_with(c.docs, "policy", "policy_number")
    expected = policy.value("policy_number") if policy else None
    paths = [f"{d.doc_type}.policy_number" for d in having]
    return [Outcome("fail", f"Policy numbers differ: {seen}.", paths, expected)]


@register(
    "claimant_match",
    kind="cross_document",
    reason="case mismatch",
    title="Claimant is the policyholder",
    description="The claimant on the claim form matches the policyholder (order, case, titles and initials ignored).",
    params={"min_similarity": number_param("Minimum similarity", "0 to 1; 1 = exact after normalising.", 0.85, 0)},
    doc_types=["case"],
)
def claimant_match(c: CaseInput) -> list[Outcome]:
    claim = _first_with(c.docs, "claim_form", "claimant_name")
    policy = _first_with(c.docs, "policy", "policyholder_name")
    if claim is None or policy is None:
        missing = "claim form claimant" if claim is None else "policy policyholder"
        return [Outcome("warn", f"Could not compare names: no {missing} in this case.")]
    claimant, holder = str(claim.value("claimant_name")), str(policy.value("policyholder_name"))
    a, b = where(claim, "claimant_name", c.docs), where(policy, "policyholder_name", c.docs)
    if same_person(claimant, holder, float(c.params.get("min_similarity", 0.85))):
        return [Outcome("pass", f"{claimant} on {a} matches {holder} on {b}.")]
    return [
        Outcome(
            "fail",
            f"Claimant {claimant} on {a} does not match policyholder {holder} on {b}.",
            ["claim_form.claimant_name", "policy.policyholder_name"],
            holder,
        )
    ]


@register(
    "incident_in_period",
    kind="cross_document",
    reason="case mismatch",
    title="Incident inside the policy period",
    description="The incident date on the claim form falls between the policy's start and end dates.",
    doc_types=["case"],
)
def incident_in_period(c: CaseInput) -> list[Outcome]:
    claim = _first_with(c.docs, "claim_form", "incident_date")
    policy = _first_with(c.docs, "policy", "period_start")
    incident = to_date(claim.value("incident_date")) if claim else None
    start = to_date(policy.value("period_start")) if policy else None
    end = to_date(policy.value("period_end")) if policy else None
    if claim is None or policy is None or incident is None or start is None or end is None:
        return [Outcome("warn", "Could not check: the incident date or the policy period was not read.")]
    period = f"{nice_date(start)} to {nice_date(end)} ({where(policy, 'period_start', c.docs)})"
    if start <= incident <= end:
        return [Outcome("pass", f"{nice_date(incident)} is within {period}.")]
    return [
        Outcome(
            "fail",
            f"Incident date {nice_date(incident)} ({where(claim, 'incident_date', c.docs)}) is outside {period}.",
            ["claim_form.incident_date"],
        )
    ]


@register(
    "claimed_equals_invoices",
    kind="cross_document",
    reason="case mismatch",
    title="Claimed amount equals the invoices",
    description="The amount claimed on the claim form equals the sum of the invoice totals in the case.",
    params={"tolerance": TOLERANCE},
    doc_types=["case"],
)
def claimed_equals_invoices(c: CaseInput) -> list[Outcome]:
    claim = _first_with(c.docs, "claim_form", "claimed_amount")
    claimed = to_number(claim.value("claimed_amount")) if claim else None
    invoices = _invoices(c.docs)
    if claim is None or claimed is None:
        return [Outcome("warn", "Could not check: no claimed amount was read from a claim form.")]
    if not invoices:
        return [Outcome("warn", "Could not check: the case has no invoice with a total.")]
    total = round(sum(t for _, t in invoices), 2)
    parts = " + ".join(money(t) for _, t in invoices)
    sums = f"{parts} = {money(total)}" if len(invoices) > 1 else money(total)
    said = f"{where(claim, 'claimed_amount', c.docs)} says {money(claimed)}"
    if abs(claimed - total) <= float(c.params.get("tolerance", 0.01)):
        return [Outcome("pass", f"{said}; invoices add up to {sums}.")]
    return [
        Outcome(
            "fail", f"{said[0].upper()}{said[1:]}; invoices add up to {sums}.", ["claim_form.claimed_amount"], total
        )
    ]


@register(
    "within_limit",
    kind="cross_document",
    reason="case mismatch",
    title="Claimed amount within the coverage limit",
    description="The amount claimed is not more than the policy's coverage limit.",
    doc_types=["case"],
)
def within_limit(c: CaseInput) -> list[Outcome]:
    claim = _first_with(c.docs, "claim_form", "claimed_amount")
    policy = _first_with(c.docs, "policy", "coverage_limit")
    claimed = to_number(claim.value("claimed_amount")) if claim else None
    limit = to_number(policy.value("coverage_limit")) if policy else None
    if claim is None or policy is None or claimed is None or limit is None:
        return [Outcome("warn", "Could not check: the claimed amount or the coverage limit was not read.")]
    lim = f"the coverage limit {money(limit)} ({where(policy, 'coverage_limit', c.docs)})"
    if claimed <= limit:
        return [Outcome("pass", f"Claimed {money(claimed)} is within {lim}.")]
    return [Outcome("fail", f"Claimed {money(claimed)} is above {lim}.", ["claim_form.claimed_amount"])]


def run_case_checks(docs: list[CaseDoc], rules: list[RuleConfig]) -> list[CheckResult]:
    """Every enabled "case" rule; like the engine, a check that cannot run becomes a warn."""
    out: list[CheckResult] = []
    for rule in rules:
        if not rule.enabled or rule.doc_type != "case":
            continue
        spec = REGISTRY.get(rule.check)
        if spec is None or spec.kind != "cross_document":
            out.append(to_result(rule, None, Outcome("warn", f"Rule {rule.name} uses an unknown case check.")))
            continue
        try:
            outcomes = spec.fn(CaseInput(docs, rule.params))
        except Exception as e:  # one broken rule must not stop the other case checks
            outcomes = [Outcome("warn", f"Rule {rule.name} could not run: {type(e).__name__}: {e}.")]
        out.extend(to_result(rule, spec, o) for o in outcomes)
    return out

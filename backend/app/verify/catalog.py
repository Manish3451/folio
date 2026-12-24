"""What the rules editor can offer (catalog) and the rules every new org starts with (default_rules).

    catalog()                 every registered check + a JSON Schema of its params
                              ──▶ GET /v1/rules/catalog ──▶ the editor draws a form per check
    default_rules("invoice")  the seeded rule rows      ──▶ POST /v1/orgs copies them into `rules`

A rule is a check plus settings: `arithmetic.total` is the check `sum_fields` with
params {"parts": ["subtotal", "tax"], "total": "total"}. Admins change params, blocking and enabled,
or add new rules from the catalog, without a deploy.
"""

from __future__ import annotations

import app.verify.case  # noqa: F401  (importing registers the cross-document checks)
import app.verify.checks  # noqa: F401  (importing registers the document checks)
from app.domain.checks import RuleConfig, RuleKind
from app.schemas.api import RuleCheckInfo
from app.verify.registry import REGISTRY


def catalog() -> list[RuleCheckInfo]:
    """Every check implementation, document checks first, then cross-document ones."""
    specs = sorted(REGISTRY.values(), key=lambda s: (s.kind == "cross_document", s.check))
    return [
        RuleCheckInfo(
            check=s.check,
            kind=s.kind,
            title=s.title,
            description=s.description,
            params_schema=s.params_schema,
            doc_types=s.doc_types,
        )
        for s in specs
    ]


def _rule(
    doc_type: str,
    name: str,
    check: str,
    description: str,
    params: dict | None = None,
    *,
    blocking: bool = True,
    enabled: bool = True,
) -> RuleConfig:
    kind: RuleKind = REGISTRY[check].kind
    return RuleConfig(
        name=name,
        doc_type=doc_type,
        kind=kind,
        check=check,
        params=params or {},
        blocking=blocking,
        enabled=enabled,
        description=description,
    )


def _common(doc_type: str) -> list[RuleConfig]:
    """The four rules every document type gets."""
    return [
        _rule(doc_type, "schema", "schema", "the data validates against the schema"),
        _rule(doc_type, "required", "required", "required fields present"),
        _rule(doc_type, "evidence.quote", "evidence_quote", "every quote is on its page and holds its value"),
        _rule(doc_type, "confidence.min", "min_confidence", "field confidence >= 0.8 on required fields", {"min": 0.8}),
    ]


def _invoice() -> list[RuleConfig]:
    t = "invoice"
    return _common(t) + [
        _rule(
            t,
            "arithmetic.lines",
            "line_items_sum",
            "quantity x unit price = amount on each line; sum(line_items.amount) = subtotal, within 0.01",
            {"table": "line_items", "total": "subtotal", "tolerance": 0.01},
        ),
        _rule(
            t,
            "arithmetic.total",
            "sum_fields",
            "subtotal + tax = total, within 0.01",
            {"parts": ["subtotal", "tax"], "total": "total", "tolerance": 0.01},
        ),
        _rule(
            t,
            "duplicate",
            "duplicate",
            "vendor_name + invoice_number not seen before",
            {"fields": ["vendor_name", "invoice_number"]},
        ),
        _rule(
            t, "dates.not_future", "not_future", "issue_date not in the future", {"field": "issue_date"}, blocking=False
        ),
        _rule(
            t,
            "dates.order",
            "date_order",
            "due_date >= issue_date",
            {"earlier": "issue_date", "later": "due_date"},
            blocking=False,
        ),
        _rule(
            t,
            "vendor.approved",
            "approved_vendor",
            "vendor_name on the approved vendors list",
            {"vendors": []},
            enabled=False,
        ),
        _rule(t, "total.limit", "in_range", "total at most the limit", {"field": "total", "max": 10000}, enabled=False),
    ]


def _case() -> list[RuleConfig]:
    t = "case"
    return [
        _rule(t, "case.policy_number_match", "policy_number_match", "same policy number on every document"),
        _rule(
            t, "case.claimant_match", "claimant_match", "claimant matches the policyholder", {"min_similarity": 0.85}
        ),
        _rule(t, "case.incident_in_period", "incident_in_period", "incident date inside the policy period"),
        _rule(
            t,
            "case.claimed_equals_invoices",
            "claimed_equals_invoices",
            "claimed amount equals the invoice totals",
            {"tolerance": 0.01},
        ),
        _rule(t, "case.within_limit", "within_limit", "claimed amount within the coverage limit"),
    ]


# Date pairs that must be in order, per document type (earlier, later).
DATE_ORDERS: dict[str, tuple[str, str]] = {"policy": ("period_start", "period_end")}


def default_rules(doc_type: str) -> list[RuleConfig]:
    """The seeded rule set for a document type. Unknown or admin-made types get the four common rules."""
    if doc_type == "invoice":
        return _invoice()
    if doc_type == "case":
        return _case()
    rules = _common(doc_type)
    if doc_type in DATE_ORDERS:
        earlier, later = DATE_ORDERS[doc_type]
        rules.append(
            _rule(
                doc_type,
                "dates.order",
                "date_order",
                f"{later} >= {earlier}",
                {"earlier": earlier, "later": later},
                blocking=False,
            )
        )
    return rules

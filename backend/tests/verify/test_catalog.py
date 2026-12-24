"""The catalog's params schemas are valid JSON Schema objects, and every seeded rule's params fit them."""

from __future__ import annotations

from typing import Any

import pytest

from app.verify.catalog import catalog, default_rules
from app.verify.registry import REGISTRY

JSON_TYPES = {"string", "number", "integer", "boolean", "array", "object", "null"}
PY_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}

INVOICE_RULES = [
    "schema",
    "required",
    "arithmetic.lines",
    "arithmetic.total",
    "evidence.quote",
    "confidence.min",
    "duplicate",
    "dates.not_future",
    "dates.order",
    "vendor.approved",
    "total.limit",
]
CASE_RULES = [
    "case.policy_number_match",
    "case.claimant_match",
    "case.incident_in_period",
    "case.claimed_equals_invoices",
    "case.within_limit",
]


def _types(prop: dict[str, Any]) -> list[str]:
    t = prop["type"]
    return t if isinstance(t, list) else [t]


def _fits(value: Any, prop: dict[str, Any]) -> bool:
    ok = any(isinstance(value, PY_TYPES[t]) and not (t != "boolean" and isinstance(value, bool)) for t in _types(prop))
    if ok and isinstance(value, list) and "items" in prop:
        ok = all(_fits(v, prop["items"]) for v in value)
    return ok


def test_catalog_lists_every_check_once() -> None:
    checks = [c.check for c in catalog()]
    assert sorted(checks) == sorted(REGISTRY) and len(checks) == len(set(checks))
    assert checks[-1] in {
        "claimant_match",
        "claimed_equals_invoices",
        "incident_in_period",
        "policy_number_match",
        "within_limit",
    }  # cross-document checks come last


@pytest.mark.parametrize("info", catalog(), ids=lambda i: i.check)
def test_params_schema_is_valid_json_schema(info) -> None:
    schema = info.params_schema
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert set(schema["required"]) <= set(schema["properties"])
    for name, prop in schema["properties"].items():
        assert set(_types(prop)) <= JSON_TYPES, name
        if "items" in prop:
            assert set(_types(prop["items"])) <= JSON_TYPES
        if "default" in prop:
            assert _fits(prop["default"], prop), (info.check, name)
    assert info.title and info.description and info.doc_types


def test_invoice_rule_names_are_the_contract() -> None:
    rules = default_rules("invoice")
    assert sorted(r.name for r in rules) == sorted(INVOICE_RULES)
    by_name = {r.name: r for r in rules}
    assert by_name["vendor.approved"].enabled is False and by_name["vendor.approved"].params == {"vendors": []}
    assert by_name["total.limit"].enabled is False and by_name["total.limit"].params["max"] == 10000
    assert by_name["dates.not_future"].blocking is False
    assert all(r.doc_type == "invoice" for r in rules)


def test_other_types_and_case() -> None:
    assert [r.name for r in default_rules("case")] == CASE_RULES
    for t in ("claim_form", "medical_report", "my_custom_type"):
        assert [r.name for r in default_rules(t)] == ["schema", "required", "evidence.quote", "confidence.min"]
    policy = {r.name: r for r in default_rules("policy")}
    assert policy["dates.order"].params == {"earlier": "period_start", "later": "period_end"}


@pytest.mark.parametrize("doc_type", ["invoice", "claim_form", "policy", "medical_report", "case"])
def test_seeded_params_fit_their_schema(doc_type: str) -> None:
    for rule in default_rules(doc_type):
        spec = REGISTRY[rule.check]
        assert rule.kind == spec.kind
        props = spec.params_schema["properties"]
        assert set(rule.params) <= set(props), rule.name
        for key, value in rule.params.items():
            assert _fits(value, props[key]), (rule.name, key)

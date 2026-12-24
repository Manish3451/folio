"""DocSchema ─▶ Pydantic model, JSON Schema, and the problems list an admin sees before saving."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.docai.schema_tools import build_model, to_json_schema, validate_definition
from app.docai.templates import TEMPLATE_SETS, TEMPLATES
from app.domain.schema import DocSchema, FieldSpec
from tests.docai import samples


def test_templates_match_the_contract():
    assert set(TEMPLATES) == {"invoice", "claim_form", "policy", "medical_report"}
    assert TEMPLATE_SETS == {
        "invoice": ["invoice"],
        "insurance_claim": ["claim_form", "policy", "medical_report", "invoice"],
        "blank": [],
    }
    invoice = TEMPLATES["invoice"]
    assert [f.name for f in invoice.fields] == list(samples.INVOICE)
    assert invoice.required_fields == ["vendor_name", "invoice_number", "issue_date", "total"]
    assert [c.name for c in invoice.field("line_items").columns] == ["description", "quantity", "unit_price", "amount"]
    assert TEMPLATES["claim_form"].required_fields == [
        "claim_number",
        "policy_number",
        "claimant_name",
        "incident_date",
        "claimed_amount",
    ]
    for schema in TEMPLATES.values():
        assert schema.version == 1 and validate_definition(schema) == []
        assert all(f.labels and f.description for f in schema.fields)


def test_model_accepts_the_answer_key_and_rejects_bad_data():
    model = build_model(TEMPLATES["invoice"])
    ok = model.model_validate(samples.INVOICE)
    dumped = ok.model_dump(by_alias=True, mode="json")
    assert dumped["issue_date"] == "2026-12-02" and dumped["line_items"][2]["amount"] == 756.0
    with pytest.raises(ValidationError) as e:
        model.model_validate({**samples.INVOICE, "total": None, "issue_date": "not a date"})
    assert {err["loc"][0] for err in e.value.errors()} == {"total", "issue_date"}


def test_enum_required_table_and_odd_names():
    schema = DocSchema(
        doc_type="odd",
        title="Odd",
        fields=[
            FieldSpec(name="status", type="enum", enum_values=["open", "paid"], required=True),
            FieldSpec(name="rows", type="table", required=True, columns=[FieldSpec(name="n", type="integer")]),
        ],
    )
    model = build_model(schema)
    assert model.model_validate({"status": "paid", "rows": [{"n": 3}]})
    with pytest.raises(ValidationError):
        model.model_validate({"status": "lost", "rows": [{"n": 3}]})
    with pytest.raises(ValidationError):
        model.model_validate({"status": "open", "rows": []})  # a required table needs a row
    clash = DocSchema(doc_type="x", title="X", fields=[FieldSpec(name="json"), FieldSpec(name="model_config")])
    assert build_model(clash).model_validate({"json": "a"}).model_dump(by_alias=True)["json"] == "a"


def test_json_schema_like_the_schema_editor():
    js = to_json_schema(TEMPLATES["invoice"])
    assert js["title"] == "Invoice" and js["version"] == 1 and js["type"] == "object"
    assert js["required"] == ["vendor_name", "invoice_number", "issue_date", "total"]
    assert js["properties"]["total"] == {"type": "number", "description": "Total amount to pay, tax included"}
    assert (
        js["properties"]["due_date"]["type"] == ["string", "null"] and js["properties"]["due_date"]["format"] == "date"
    )
    items = js["properties"]["line_items"]
    assert items["type"] == "array" and set(items["items"]["properties"]) == {
        "description",
        "quantity",
        "unit_price",
        "amount",
    }


def test_validate_definition_finds_admin_mistakes():
    bad = DocSchema(
        doc_type="Bad Type",
        title="",
        version=0,
        fields=[
            FieldSpec(name="Total"),
            FieldSpec(name="dup"),
            FieldSpec(name="dup"),
            FieldSpec(name="kind", type="enum"),
            FieldSpec(name="rows", type="table"),
            FieldSpec(name="class"),
            FieldSpec(name="model_x"),
            FieldSpec(name="x", labels=[" "]),
            FieldSpec(name="t", type="table", columns=[FieldSpec(name="inner", type="table")]),
        ],
    )
    problems = validate_definition(bad)
    expected = [
        "document type 'Bad Type' is not snake_case",
        "the title is empty",
        "the version must be 1 or more",
        "field 'Total' is not snake_case (lower case letters, digits and _)",
        "field 'dup' appears more than once",
        "enum field 'kind' has no enum_values",
        "table field 'rows' has no columns",
        "field 'class' is a reserved name",
        "field 'model_x' is a reserved name",
        "field 'x' has an empty label",
        "table 't': field 'inner': a table cannot contain another table",
    ]
    assert problems == expected
    assert (
        "reserved for documents nobody recognised"
        in validate_definition(DocSchema(doc_type="unknown", title="U", fields=[FieldSpec(name="a")]))[0]
    )

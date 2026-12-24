"""DocSchema: what to pull out of one document type. Stored in the `schemas` table and edited in the UI.

A schema is data, not code, so an admin can add a field without a deploy:

    DocSchema(doc_type="invoice", version=3, fields=[
        FieldSpec(name="total", type="money", required=True, labels=["total", "amount due"]),
        FieldSpec(name="line_items", type="table", columns=[FieldSpec(name="amount", type="money"), ...]),
    ])

`labels` feed the free label rules, `description` is what a paid model is told, `keywords` feed the
free classifier. app/docai turns a DocSchema into a Pydantic model and a JSON Schema.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FieldType = Literal["text", "money", "number", "integer", "date", "boolean", "enum", "table"]

UNKNOWN_TYPE = "unknown"  # the explicit "I don't know what this is" class


class FieldSpec(BaseModel):
    name: str  # snake_case, unique within its schema (or table)
    type: FieldType = "text"
    required: bool = False
    description: str = ""
    labels: list[str] = Field(default_factory=list)  # printed labels that precede the value
    enum_values: list[str] = Field(default_factory=list)  # for type="enum"
    columns: list[FieldSpec] = Field(default_factory=list)  # for type="table": one spec per column
    # The value may be printed WITHOUT a label as the letterhead (the big name at the top of page 1),
    # e.g. a vendor or insurer name. Used by the free rules only when no label matched.
    letterhead: bool = False


class DocSchema(BaseModel):
    doc_type: str  # e.g. "invoice", "claim_form", "policy", "medical_report"
    title: str  # "Invoice"
    version: int = 1
    description: str = ""
    keywords: list[str] = Field(default_factory=list)  # words that suggest this type, for the classifier
    fields: list[FieldSpec] = Field(default_factory=list)

    def field(self, name: str) -> FieldSpec | None:
        return next((f for f in self.fields if f.name == name), None)

    @property
    def required_fields(self) -> list[str]:
        return [f.name for f in self.fields if f.required]

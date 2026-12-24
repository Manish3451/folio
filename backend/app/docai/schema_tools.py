"""Schema tools: one DocSchema (data an admin wrote) ─▶ a Pydantic model, a JSON Schema, and a list of problems.

    DocSchema ──build_model──────▶ Invoice(BaseModel)   validates extracted data ("valid": true/false)
              ──to_json_schema───▶ {"title", "version", "required", "properties"}   shown in the UI, sent to models
              ──validate_definition▶ ["field 'Total' is not snake_case", ...]      checked before saving

Field types map like this:
    text → str   money, number → float   integer → int   date → date (ISO string in JSON)
    boolean → bool   enum → one of enum_values   table → list of row models (one per column spec)
A required field has no default; any other field may be null.
"""

from __future__ import annotations

import datetime as dt
import keyword
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from app.domain.schema import UNKNOWN_TYPE, DocSchema, FieldSpec

SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
# Names that would clash with Pydantic's own attributes if the schema is exported as a plain class.
RESERVED = {"dict", "json", "copy", "schema", "schema_json", "construct", "validate", "fields", "parse_obj",
            "parse_raw", "parse_file", "from_orm", "update_forward_refs"}  # fmt: skip

_SIMPLE: dict[str, Any] = {"text": str, "money": float, "number": float, "integer": int, "date": dt.date,
                           "boolean": bool}  # fmt: skip
_JSON_TYPES = {"text": "string", "money": "number", "number": "number", "integer": "integer", "date": "string",
               "boolean": "boolean", "enum": "string"}  # fmt: skip


def _class_name(name: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^a-zA-Z0-9]+", name) if part) or "Model"


def _python_type(spec: FieldSpec, owner: str) -> Any:
    if spec.type == "table":
        return list[_model(f"{owner}{_class_name(spec.name)}Row", spec.columns)]  # type: ignore[valid-type]
    if spec.type == "enum":
        return Literal[tuple(spec.enum_values)] if spec.enum_values else str  # type: ignore[valid-type]
    return _SIMPLE[spec.type]


def _model(class_name: str, specs: list[FieldSpec]) -> type[BaseModel]:
    """Fields get safe internal names (f0, f1, ...) with the schema's name as alias, so any name an admin
    picks (even "json" or "model_x") cannot break the model."""
    fields: dict[str, Any] = {}
    for i, spec in enumerate(specs):
        t = _python_type(spec, class_name)
        if spec.required:
            extra = {"min_length": 1} if spec.type == "table" else {}
            fields[f"f{i}"] = (Annotated[t, Field(alias=spec.name, description=spec.description, **extra)], ...)
        else:
            default: Any = [] if spec.type == "table" else None
            fields[f"f{i}"] = (t | None, Field(default=default, alias=spec.name, description=spec.description))
    return create_model(class_name, __config__=ConfigDict(extra="ignore"), **fields)  # type: ignore[call-overload]


def build_model(schema: DocSchema) -> type[BaseModel]:
    """The Pydantic model for this schema. Validate with model_validate(data); dump with by_alias=True."""
    return _model(_class_name(schema.doc_type), schema.fields)


def _property(spec: FieldSpec) -> dict[str, Any]:
    if spec.type == "table":
        prop: dict[str, Any] = {"type": "array", "items": _object(spec.columns)}
    else:
        json_type = _JSON_TYPES[spec.type]
        prop = {"type": json_type if spec.required else [json_type, "null"]}
        if spec.type == "date":
            prop["format"] = "date"
        if spec.type == "enum" and spec.enum_values:
            prop["enum"] = list(spec.enum_values) + ([] if spec.required else [None])
    if spec.description:
        prop["description"] = spec.description
    return prop


def _object(specs: list[FieldSpec]) -> dict[str, Any]:
    return {
        "type": "object",
        "required": [s.name for s in specs if s.required],
        "properties": {s.name: _property(s) for s in specs},
    }


def to_json_schema(schema: DocSchema) -> dict[str, Any]:
    """A plain JSON Schema (as in the schema editor), easy to read and to give to any model."""
    out: dict[str, Any] = {"title": schema.title, "version": schema.version}
    if schema.description:
        out["description"] = schema.description
    return out | _object(schema.fields)


def _field_problems(specs: list[FieldSpec], where: str, nested: bool) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for spec in specs:
        name = spec.name
        if not SNAKE.match(name):
            problems.append(f"{where}field {name!r} is not snake_case (lower case letters, digits and _)")
        elif keyword.iskeyword(name) or name in RESERVED or name.startswith("model_"):
            problems.append(f"{where}field {name!r} is a reserved name")
        if name in seen:
            problems.append(f"{where}field {name!r} appears more than once")
        seen.add(name)
        if spec.type == "enum" and not spec.enum_values:
            problems.append(f"{where}enum field {name!r} has no enum_values")
        if spec.type == "enum" and len(set(spec.enum_values)) != len(spec.enum_values):
            problems.append(f"{where}enum field {name!r} lists a value twice")
        if spec.type != "enum" and spec.enum_values:
            problems.append(f"{where}field {name!r} has enum_values but is not an enum")
        if spec.type == "table":
            if nested:
                problems.append(f"{where}field {name!r}: a table cannot contain another table")
            elif not spec.columns:
                problems.append(f"{where}table field {name!r} has no columns")
            else:
                problems += _field_problems(spec.columns, f"{where}table {name!r}: ", nested=True)
        elif spec.columns:
            problems.append(f"{where}field {name!r} has columns but is not a table")
        if any(not label.strip() for label in spec.labels):
            problems.append(f"{where}field {name!r} has an empty label")
    return problems


def validate_definition(schema: DocSchema) -> list[str]:
    """Problems with a schema an admin wrote, as sentences. Empty list = fine to save."""
    problems: list[str] = []
    if not SNAKE.match(schema.doc_type):
        problems.append(f"document type {schema.doc_type!r} is not snake_case")
    if schema.doc_type == UNKNOWN_TYPE:
        problems.append(f"document type {UNKNOWN_TYPE!r} is reserved for documents nobody recognised")
    if not schema.title.strip():
        problems.append("the title is empty")
    if schema.version < 1:
        problems.append("the version must be 1 or more")
    if not schema.fields:
        problems.append("the schema has no fields")
    return problems + _field_problems(schema.fields, "", nested=False)

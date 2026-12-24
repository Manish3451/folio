"""Is the JSON well formed and complete?

schema    the data validated against the Pydantic model built from the schema (DA sets `valid`)
required  every required field has a value ("missing field" when not)
"""

from __future__ import annotations

from app.verify.registry import CheckInput, Outcome, fields_param, register
from app.verify.values import get_path, is_missing, label


@register(
    "schema",
    kind="schema",
    reason="schema",
    title="Valid JSON for the schema",
    description="The extracted data passes the schema's validation (types, enums, table shape).",
)
def schema_valid(c: CheckInput) -> list[Outcome]:
    if c.extraction.valid:
        return [
            Outcome("pass", f"The data matches the {c.schema.title} schema (version {c.extraction.schema_version}).")
        ]
    errors = c.extraction.validation_errors
    shown = "; ".join(errors[:3]) + (f" (and {len(errors) - 3} more)" if len(errors) > 3 else "")
    return [Outcome("fail", f"The data does not match the {c.schema.title} schema: {shown or 'not validated'}.")]


@register(
    "required",
    kind="required",
    reason="missing field",
    title="Required fields present",
    description="Every required field has a value. Leave the list empty to use the schema's required fields.",
    params={"fields": fields_param("Fields that must have a value (empty = the schema's required fields).", [])},
)
def required_fields(c: CheckInput) -> list[Outcome]:
    wanted: list[str] = c.params.get("fields") or c.schema.required_fields
    if not wanted:
        return [Outcome("pass", "This schema has no required fields.")]
    missing = [name for name in wanted if is_missing(get_path(c.extraction.data, name))]
    if not missing:
        return [Outcome("pass", f"All {len(wanted)} required fields have a value.")]
    names = ", ".join(label(m) for m in missing)
    return [Outcome("fail", f"Missing required field{'s' if len(missing) > 1 else ''}: {names}.", missing)]

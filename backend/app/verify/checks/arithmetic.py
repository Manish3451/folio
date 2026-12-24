"""Do the numbers add up? Plain arithmetic, so the answer is exact and explainable.

    line_items_sum   every line:  quantity x unit_price = amount
                     all lines:   sum(amount)           = subtotal
    sum_fields       subtotal + tax = total

    "Subtotal 2,400.00 + tax 192.00 = 2,592.00, but the total read from page 1 is 2,952.00"
                                       └── expected = 2592.0, offered to the reviewer as the fix

A missing input never crashes and never passes silently: the check says "warn: could not check".
"""

from __future__ import annotations

from typing import Any

from app.verify.registry import TOLERANCE, CheckInput, Outcome, field_param, fields_param, register
from app.verify.values import get_path, label, money, read_from, to_number


def _rows(data: dict[str, Any], table: str) -> list[dict[str, Any]]:
    rows = get_path(data, table)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _line_problems(rows: list[dict[str, Any]], c: CheckInput, tolerance: float) -> list[Outcome]:
    """quantity x unit_price = amount on each line that has all three numbers."""
    table, qty_col = c.params.get("table", "line_items"), c.params.get("quantity", "quantity")
    price_col, amount_col = c.params.get("unit_price", "unit_price"), c.params.get("amount", "amount")
    out = []
    for i, row in enumerate(rows):
        qty, price, amount = (to_number(row.get(k)) for k in (qty_col, price_col, amount_col))
        if qty is None or price is None or amount is None:
            continue
        product = round(qty * price, 2)
        if abs(product - amount) > tolerance:
            out.append(
                Outcome(
                    "fail",
                    f"Line {i + 1}: {qty:g} x {money(price)} = {money(product)}, but its amount is {money(amount)}.",
                    [f"{table}[{i}].{amount_col}"],
                    product,
                )
            )
    return out


@register(
    "line_items_sum",
    kind="arithmetic",
    reason="arithmetic",
    title="Line items add up",
    description="Each line's quantity x unit price equals its amount, and the amounts add up to the subtotal.",
    params={
        "table": field_param("The table field with the lines.", "line_items"),
        "quantity": field_param("Column with the quantity.", "quantity"),
        "unit_price": field_param("Column with the unit price.", "unit_price"),
        "amount": field_param("Column with the line amount.", "amount"),
        "total": field_param("Field the amounts must add up to.", "subtotal"),
        "tolerance": TOLERANCE,
    },
)
def line_items_sum(c: CheckInput) -> list[Outcome]:
    tolerance = float(c.params.get("tolerance", 0.01))
    table, amount_col = c.params.get("table", "line_items"), c.params.get("amount", "amount")
    total_field = c.params.get("total", "subtotal")
    rows = _rows(c.extraction.data, table)
    if not rows:
        return [Outcome("warn", f"Could not check: no {label(table)} were read.")]
    problems = _line_problems(rows, c, tolerance)
    amounts = [to_number(r.get(amount_col)) for r in rows]
    known = [a for a in amounts if a is not None]
    total = to_number(get_path(c.extraction.data, total_field))
    if total is None or len(known) < len(rows):
        if problems:
            return problems
        missing = label(total_field) if total is None else f"{len(rows) - len(known)} line amounts"
        return [Outcome("warn", f"Could not add up the lines: {missing} not read.")]
    computed = round(sum(known), 2)
    if abs(computed - total) > tolerance:
        parts = " + ".join(money(a) for a in known) if len(known) <= 4 else f"{len(known)} line amounts"
        where = read_from(c.extraction, total_field)
        problems.append(
            Outcome(
                "fail",
                f"Lines {parts} = {money(computed)}, but the {label(total_field)} {where} is {money(total)}.",
                [total_field],
                computed,
            )
        )
    if problems:
        return problems
    paths = [f"{table}[{i}].{amount_col}" for i in range(len(rows))] + [total_field]
    return [Outcome("pass", f"{len(rows)} lines add up to the {label(total_field)} {money(total)}.", paths)]


@register(
    "sum_fields",
    kind="arithmetic",
    reason="arithmetic",
    title="Fields add up to a total",
    description="The sum of some fields equals another field, e.g. subtotal + tax = total.",
    params={
        "parts": fields_param("Fields to add.", ["subtotal", "tax"]),
        "total": field_param("Field the sum must equal.", "total"),
        "tolerance": TOLERANCE,
    },
    required=["parts", "total"],
)
def sum_fields(c: CheckInput) -> list[Outcome]:
    parts: list[str] = c.params.get("parts", ["subtotal", "tax"])
    total_field: str = c.params.get("total", "total")
    tolerance = float(c.params.get("tolerance", 0.01))
    values = {p: to_number(get_path(c.extraction.data, p)) for p in parts}
    total = to_number(get_path(c.extraction.data, total_field))
    missing = [label(p) for p, v in values.items() if v is None] + ([label(total_field)] if total is None else [])
    if missing:
        return [Outcome("warn", f"Could not check: {', '.join(missing)} not read.")]
    assert total is not None  # narrowed above, for the type checker
    computed = round(sum(v for v in values.values() if v is not None), 2)
    written = " + ".join(f"{label(p)} {money(v)}" for p, v in values.items() if v is not None)
    written = written[0].upper() + written[1:]
    if abs(computed - total) <= tolerance:
        return [Outcome("pass", f"{written} = {money(computed)}, the {label(total_field)}.", [*parts, total_field])]
    where = read_from(c.extraction, total_field)
    return [
        Outcome(
            "fail",
            f"{written} = {money(computed)}, but the {label(total_field)} {where} is {money(total)}.",
            [total_field],
            computed,
        )
    ]

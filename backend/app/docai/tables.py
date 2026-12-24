"""Table reader: line-item tables from line boxes, no model needed.

    header row     Description        Qty    Unit price    Amount     ← found by column labels
                   │                   │        │            │         (each header cell = a column)
    body rows      Task chair, grey    4      189.00       756.00     ← every Line goes to the column
                   Desk lamp           2       45.00        90.00        it overlaps most
                   (LED, warm white)                                  ← only a text cell: wraps the row above
    stop           Subtotal                               1,565.00    ← a label of another field, a big
                                                                         gap, or a row with no number

Two callers:
- read_table(page, columns, stop_labels): schema driven. The header is the row whose cells match
  the most column labels of a table FieldSpec; cells keep their Lines, so every cell value gets
  its own evidence box ("line_items[2].amount").
- read_receipt_items(page, columns): till-receipt style, no header row:
      Printer maintenance visit                ← description (the row above)
        1.5 x 23.69                  35.54     ← quantity x unit price, amount on the right
- detect_tables(page): no schema. A row of 3+ word-only cells followed by rows with numbers. The
  reader stores these in ParsedDoc.tables for search and display.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import median

from app.docai.layout import rows, x_overlap
from app.docai.values import label_pattern, norm
from app.domain.parsed import Box, Line, Page, Table
from app.domain.schema import FieldSpec

MAX_ROW_GAP = 2.5  # a vertical gap of more than this many row heights ends the table
NUMERIC = ("money", "number", "integer")
GENERIC_STOP = ["total", "subtotal", "sub total", "tax", "vat", "balance", "amount due", "grand total"]

Cells = dict[str, list[Line]]  # column key ─▶ the Lines in that cell (more than one when it wraps)


@dataclass
class Column:
    key: str  # the column FieldSpec's name, or the header text for an unmatched/generic column
    header: Line
    spec: FieldSpec | None = None


@dataclass
class TableRows:
    page: int
    columns: list[Column]
    rows: list[Cells] = field(default_factory=list)

    @property
    def lines(self) -> list[Line]:
        return [c.header for c in self.columns] + [ln for row in self.rows for lines in row.values() for ln in lines]


def _header_text(line: Line) -> str:
    return re.sub(r"\(.*?\)", "", norm(line.text)).strip(" :#")  # "Unit price (USD):" → "unit price"


def _matches(line: Line, spec: FieldSpec) -> int:
    """Length of the longest label of `spec` that the header cell starts with (0 = no match)."""
    text = _header_text(line)
    best = 0
    for label in spec.labels or [spec.name.replace("_", " ")]:
        if re.match(label_pattern(label), text):
            best = max(best, len(label))
    return best


def _column_for(line: Line, columns: list[Column]) -> Column:
    """The column a body Line belongs to: the header it overlaps most, else the nearest header."""
    assert line.box is not None
    box = line.box

    def score(c: Column) -> tuple[float, float]:
        hb = c.header.box
        assert hb is not None
        centre = abs((hb.left + hb.right) / 2 - (box.left + box.right) / 2)
        return (x_overlap(hb, box), -centre)

    return max(columns, key=score)


def _starts_with_any(lines: list[Line], patterns: list[str]) -> bool:
    return any(re.match(p, norm(ln.text)) for ln in lines for p in patterns)


def _collect(
    page_rows: list[list[Line]],
    start: int,
    columns: list[Column],
    stop: list[str],
    is_row: Callable[[Cells], bool],
    text_key: str | None,
) -> list[Cells]:
    """Body rows under the header at page_rows[start], until a stop label, a big gap or a non-row."""
    header = page_rows[start]
    row_height = median(ln.box.bottom - ln.box.top for ln in header if ln.box) or 0.01
    prev_bottom = max(ln.box.bottom for ln in header if ln.box)
    patterns = [label_pattern(s) for s in stop]
    body: list[Cells] = []
    for row in page_rows[start + 1 :]:
        if any(ln.box is None for ln in row):
            break
        top = min(ln.box.top for ln in row if ln.box)
        if top - prev_bottom > MAX_ROW_GAP * row_height or _starts_with_any(row, patterns):
            break
        cells: Cells = {}
        for line in row:
            cells.setdefault(_column_for(line, columns).key, []).append(line)
        if not is_row(cells):
            if body and text_key is not None and list(cells) == [text_key]:
                body[-1].setdefault(text_key, []).extend(cells[text_key])  # a wrapped description
                prev_bottom = max(ln.box.bottom for ln in row if ln.box)
                continue
            break
        body.append(cells)
        prev_bottom = max(ln.box.bottom for ln in row if ln.box)
    return body


def read_table(page: Page, columns: list[FieldSpec], stop_labels: list[str]) -> TableRows | None:
    """The table on this page whose header best matches `columns` (at least 2 of them), or None."""
    page_rows = rows(page)
    best: tuple[int, int, list[Column]] | None = None
    for i, row in enumerate(page_rows):
        if len(row) < 2 or any(ln.box is None for ln in row):
            continue
        found: list[Column] = []
        used: set[str] = set()
        for line in row:
            ranked = sorted(((_matches(line, s), s) for s in columns if s.name not in used), key=lambda t: -t[0])
            if ranked and ranked[0][0] > 0:
                used.add(ranked[0][1].name)
                found.append(Column(key=ranked[0][1].name, header=line, spec=ranked[0][1]))
            else:
                found.append(Column(key=f"_{_header_text(line)}", header=line))  # a column the schema lacks
        if len(used) >= 2 and (best is None or len(used) > best[0]):
            best = (len(used), i, found)
    if best is None:
        return None
    _, start, cols = best
    numeric = {c.key for c in cols if c.spec is not None and c.spec.type in NUMERIC}
    text_key = next((c.key for c in cols if c.spec is not None and c.spec.type == "text"), None)

    def is_row(cells: Cells) -> bool:
        return bool(numeric & cells.keys()) if numeric else len(cells) >= 2

    body = _collect(page_rows, start, cols, stop_labels, is_row, text_key)
    return TableRows(page=page.number, columns=cols, rows=body)


_QTY_X_PRICE = re.compile(r"^\s*(\d[\d.,]*)\s*[x×@]\s*((?:[$€£]\s*)?\d[\d.,]*)\s*$", re.I)


def read_receipt_items(page: Page, columns: list[FieldSpec]) -> TableRows | None:
    """Items printed as "description" over "qty x price ... amount". Needs columns shaped like
    (text, number, money, money): description, quantity, unit price, amount, in schema order."""
    text_col = next((c for c in columns if c.type == "text"), None)
    qty_col = next((c for c in columns if c.type in ("number", "integer")), None)
    money = [c for c in columns if c.type == "money"]
    if text_col is None or qty_col is None or len(money) != 2:
        return None
    page_rows = rows(page)
    found = TableRows(page=page.number, columns=[])
    for i, row in enumerate(page_rows[1:], start=1):
        m = _QTY_X_PRICE.match(row[0].text)
        above = page_rows[i - 1]
        if m is None or len(row) != 2 or len(above) != 1 or not re.search(r"[A-Za-z]{2}", above[0].text):
            continue
        # each cell quotes the exact part of the line it came from ("23.69" out of "1.5 x 23.69")
        qty, price = (row[0].model_copy(update={"text": g}) for g in m.groups())
        found.rows.append({text_col.name: [above[0]], qty_col.name: [qty], money[0].name: [price],
                           money[1].name: [row[1]]})  # fmt: skip
    return found if found.rows else None


def _word_cell(line: Line) -> bool:
    return bool(re.search(r"[A-Za-z]{2}", line.text)) and not re.search(r"\d", line.text)


def detect_tables(page: Page) -> list[Table]:
    """Tables found by shape alone (no schema), first row = header."""
    page_rows = rows(page)
    tables: list[Table] = []
    i = 0
    while i < len(page_rows):
        row = page_rows[i]
        if len(row) < 3 or not all(ln.box is not None and _word_cell(ln) for ln in row):
            i += 1
            continue
        cols = [Column(key=f"c{j}", header=ln) for j, ln in enumerate(row)]

        def is_row(cells: Cells) -> bool:
            return len(cells) >= 2 and any(re.search(r"\d", ln.text) for lines in cells.values() for ln in lines)

        body = _collect(page_rows, i, cols, GENERIC_STOP, is_row, "c0")
        if not body:
            i += 1
            continue
        grid = [[ln.text for ln in row]]
        grid += [[" ".join(ln.text for ln in cells.get(c.key, [])) for c in cols] for cells in body]
        boxes = [ln.box for ln in row] + [ln.box for cells in body for lines in cells.values() for ln in lines]
        box = boxes[0]
        for b in boxes[1:]:
            box = box.union(b) if box and b else box
        tables.append(Table(page=page.number, rows=grid, box=box if isinstance(box, Box) else None))
        i += 1 + len(body)
    return tables

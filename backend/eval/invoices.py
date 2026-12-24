"""SYNTHETIC invoices: the answer key first, then the printed page drawn from it.

    random seed ──▶ make_invoice() ──▶ Invoice(fields = answer key, style = how to print it)
                                          │
                                          └──▶ render_invoice() ──▶ text PDF in one of 6 layouts

Why the answer key comes first: the eval compares what Folio reads with what we KNOW is on the page.
Because we drew the page ourselves from these values, the answer key is exact (no human labelling).
A planted error changes what is PRINTED (e.g. a total with two digits swapped), and the answer key
records the printed value plus which check should catch it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fpdf import FPDF

from eval import fakes

LAYOUTS = ("classic_left", "right_header", "table_first", "two_column", "receipt", "boxed_form")
ERROR_KINDS = ("swapped_total", "lines_mismatch", "missing_invoice_number", "future_issue_date", "due_before_issue")

# Which verification rule should catch each planted error, the review reason it shows, and whether it is
# blocking (sends the invoice to review) or a warning only (EVAL.md case 7: a future date is a warning).
EXPECTED_CHECK: dict[str, tuple[str, str, bool]] = {
    "swapped_total": ("arithmetic.total", "arithmetic", True),
    "lines_mismatch": ("arithmetic.lines", "arithmetic", True),
    "missing_invoice_number": ("required", "missing field", True),
    "future_issue_date": ("dates.not_future", "business rule", False),
    "due_before_issue": ("dates.order", "business rule", False),
}
FIXED_DATE = datetime(2026, 12, 1, tzinfo=UTC)  # PDF creation date, so files are byte-identical per seed
_TABLE_HEADERS = (
    ("Description", "Qty", "Unit Price", "Amount"),
    ("Item", "Quantity", "Rate", "Line Total"),
    ("Details", "Units", "Price", "Total"),
)


@dataclass
class Style:
    """How one invoice prints its values. Not part of the answer key: any style must give the same JSON."""

    labels: dict[str, str]
    date_format: str
    comma_money: bool
    currency_mode: str  # "label" (a Currency: line), "prefix" (code before totals) or "none"
    table_header: tuple[str, str, str, str]


@dataclass
class Invoice:
    doc_id: str
    layout: str
    fields: dict[str, Any]  # the 14 invoice template fields, JSON-safe (ISO dates, floats), None = not printed
    style: Style
    vendor_address: list[str] = field(default_factory=list)
    buyer_address: list[str] = field(default_factory=list)
    planted: str | None = None  # one of ERROR_KINDS

    # --- printed forms of values ---
    def date_text(self, name: str) -> str | None:
        value = self.fields[name]
        return date.fromisoformat(value).strftime(self.style.date_format) if value else None

    def money(self, value: float | None, prefix: bool = False) -> str | None:
        if value is None:
            return None
        text = f"{value:,.2f}" if self.style.comma_money else f"{value:.2f}"
        if prefix and self.style.currency_mode == "prefix" and self.fields["currency"]:
            return f"{self.fields['currency']} {text}"
        return text

    def printed(self, name: str) -> str | None:
        """The text printed for a scalar field, or None when the field is not on the page."""
        if name in ("issue_date", "due_date"):
            return self.date_text(name)
        if name in ("subtotal", "tax", "total"):
            return self.money(self.fields[name], prefix=True)
        if name == "currency" and self.style.currency_mode != "label":
            return None
        value = self.fields[name]
        return None if value is None else str(value)

    def label(self, name: str) -> str:
        if name == "tax" and self.fields["tax_rate"] is not None:
            return f"{self.style.labels['tax']} ({self.fields['tax_rate']:g}%)"
        return self.style.labels[name]

    def header_pairs(self) -> list[tuple[str, str, str]]:
        """(field, label, printed value) for the header fields, in print order. Empty value = absent field."""
        names = ("invoice_number", "issue_date", "due_date", "po_number", "payment_terms", "currency")
        return [(n, self.label(n), self.printed(n) or "") for n in names]

    def totals(self) -> list[tuple[str, str]]:
        names = ("subtotal", "tax", "total")
        return [(self.label(n), self.printed(n) or "") for n in names if self.printed(n)]

    def item_rows(self) -> list[tuple[str, str, str, str]]:
        return [
            (
                it["description"],
                f"{it['quantity']:g}",
                self.money(it["unit_price"]) or "",
                self.money(it["amount"]) or "",
            )
            for it in self.fields["line_items"]
        ]


def _number(rng: random.Random, year: int) -> str:
    style = rng.randrange(4)
    if style == 0:
        return f"INV-{year}-{rng.randint(1, 9999):04d}"
    if style == 1:
        return f"A{rng.randint(10000, 99999)}"
    if style == 2:
        return f"{year}/{rng.randint(100, 999)}"
    return f"BL-{rng.randint(100000, 999999)}"


def _items(rng: random.Random, names: tuple[str, ...]) -> list[dict[str, Any]]:
    items = []
    for desc in rng.sample(names, rng.randint(1, min(8, len(names)))):
        qty = rng.choice((1, 2, 3, 4, 5, 6, 10, 12, 20, 1.5, 2.5))
        price = round(rng.uniform(12, 900), 2)
        items.append({"description": desc, "quantity": qty, "unit_price": price, "amount": round(qty * price, 2)})
    return items


def swap_digits(value: float, rng: random.Random) -> float:
    """Swap two neighbouring, different digits of an amount: the classic typing slip (2592.00 -> 2952.00)."""
    digits = list(f"{value:.2f}".replace(".", ""))
    # never move a 0 to the front: "100.10" -> "010.10" would silently become a shorter number
    spots = [i for i in range(len(digits) - 1) if digits[i] != digits[i + 1] and not (i == 0 and digits[1] == "0")]
    i = rng.choice(spots)
    digits[i], digits[i + 1] = digits[i + 1], digits[i]
    return int("".join(digits)) / 100


def make_invoice(
    rng: random.Random,
    doc_id: str,
    layout: str,
    as_of: date,
    planted: str | None = None,
    *,
    vendor: str | None = None,
    item_names: tuple[str, ...] = fakes.ITEMS,
    issue: date | None = None,
) -> Invoice:
    """Draw one invoice's values. `as_of` is the eval's "today": clean invoices are dated before it.
    Claim packets pass their own vendor, items and issue date (a repair shop bills after the accident)."""
    issue = issue or as_of - timedelta(days=rng.randint(5, 400))
    if planted == "future_issue_date":
        issue = as_of + timedelta(days=rng.randint(20, 200))
    has_due = rng.random() < 0.7 or planted == "due_before_issue"
    due = issue + timedelta(days=rng.choice((15, 30, 60))) if has_due else None
    if planted == "due_before_issue":
        due = issue - timedelta(days=rng.randint(5, 25))

    items = _items(rng, item_names)
    lines_sum = round(sum(it["amount"] for it in items), 2)
    has_tax = rng.random() < 0.85 or planted == "lines_mismatch"
    rate = rng.choice(fakes.TAX_RATES) if has_tax else None
    subtotal = lines_sum
    if planted == "lines_mismatch":  # printed subtotal does not equal the sum of the lines
        subtotal = round(lines_sum + rng.choice((-1, 1)) * rng.randint(10, 90), 2)
    tax = round(subtotal * rate / 100, 2) if rate is not None else None
    total = round(subtotal + (tax or 0.0), 2)
    if planted == "swapped_total":
        total = swap_digits(total, rng)
    show_subtotal = has_tax or rng.random() < 0.5

    currency_mode = rng.choice(("label", "prefix", "none"))
    fields: dict[str, Any] = {
        "vendor_name": vendor or fakes.vendor_name(rng),
        "vendor_tax_id": fakes.tax_id(rng) if rng.random() < 0.7 else None,
        "invoice_number": None if planted == "missing_invoice_number" else _number(rng, issue.year),
        "issue_date": issue.isoformat(),
        "due_date": due.isoformat() if due else None,
        "buyer_name": fakes.buyer_name(rng) if rng.random() < 0.9 else None,
        "currency": None if currency_mode == "none" else rng.choice(fakes.CURRENCIES),
        "line_items": items,
        "subtotal": subtotal if show_subtotal else None,
        "tax": tax,
        "total": total,
        "payment_terms": rng.choice(fakes.TERMS) if rng.random() < 0.6 else None,
        "po_number": f"PO-{rng.randint(10000, 99999)}" if rng.random() < 0.5 else None,
        "tax_rate": rate,
    }
    style = Style(
        labels={name: rng.choice(options) for name, options in fakes.LABELS.items()},
        date_format=rng.choice(fakes.DATE_FORMATS),
        comma_money=rng.random() < 0.7,
        currency_mode=currency_mode,
        table_header=rng.choice(_TABLE_HEADERS),
    )
    return Invoice(
        doc_id=doc_id,
        layout=layout,
        fields=fields,
        style=style,
        vendor_address=fakes.address(rng),
        buyer_address=fakes.address(rng),
        planted=planted,
    )


# ---------------- drawing ----------------


class Sheet(FPDF):
    """An fpdf2 page with the SYNTHETIC stamp on top and the made-up notice at the bottom of every page."""

    def __init__(self, width_mm: float = 210, height_mm: float = 297) -> None:
        super().__init__(unit="mm", format=(width_mm, height_mm))
        self.set_creation_date(FIXED_DATE)
        self.set_auto_page_break(auto=True, margin=14)
        self.set_margins(10, 10, 10)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 7)
        self.set_text_color(170, 0, 0)
        self.cell(0, 4, fakes.STAMP, align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def footer(self) -> None:
        self.set_y(-10)
        self.set_font("Helvetica", "", 6)
        self.set_text_color(120, 120, 120)
        self.multi_cell(0, 3, fakes.FOOTER, align="C")
        self.set_text_color(0, 0, 0)

    def font(self, size: float, bold: bool = False) -> None:
        self.set_font("Helvetica", "B" if bold else "", size)

    def line_text(self, text: str, h: float = 5.5, size: float = 10, bold: bool = False, align: str = "L") -> None:
        self.font(size, bold)
        self.cell(0, h, text, align=align, new_x="LMARGIN", new_y="NEXT")

    def pair(self, label: str, value: str, label_w: float = 42, h: float = 6, x: float | None = None) -> None:
        if x is not None:
            self.set_x(x)
        self.font(10, bold=True)
        self.cell(label_w, h, label)
        self.font(10)
        self.cell(0, h, value, new_x="LMARGIN", new_y="NEXT")

    def items_table(self, inv: Invoice, widths: tuple[float, float, float, float] = (95, 20, 35, 40)) -> None:
        self.font(9.5, bold=True)
        self.set_fill_color(230, 230, 230)
        for w, head, align in zip(widths, inv.style.table_header, "LRRR", strict=True):
            self.cell(w, 7, head, border=1, align=align, fill=True)
        self.ln()
        self.font(9.5)
        for row in inv.item_rows():
            for w, cell, align in zip(widths, row, "LRRR", strict=True):
                self.cell(w, 6.5, cell, border=1, align=align)
            self.ln()
        self.ln(3)

    def totals_block(self, inv: Invoice, x: float = 120, label_w: float = 40, value_w: float = 40) -> None:
        for label, value in inv.totals():
            self.set_x(x)
            self.font(10, bold=label == inv.label("total"))
            self.cell(label_w, 6.5, label)
            self.cell(value_w, 6.5, value, align="R", new_x="LMARGIN", new_y="NEXT")
        self.ln(3)

    def vendor_block(self, inv: Invoice, size: float = 15) -> None:
        self.line_text(inv.fields["vendor_name"], h=8, size=size, bold=True)
        for line in inv.vendor_address:
            self.line_text(line, h=5, size=9)
        if inv.fields["vendor_tax_id"]:
            self.line_text(f"{inv.label('vendor_tax_id')} {inv.fields['vendor_tax_id']}", h=5, size=9)

    def buyer_block(self, inv: Invoice, x: float | None = None) -> None:
        if not inv.fields["buyer_name"]:
            return
        for text, bold in [(inv.label("buyer_name"), True), (inv.fields["buyer_name"], False)] + [
            (line, False) for line in inv.buyer_address
        ]:
            if x is not None:
                self.set_x(x)
            self.font(10, bold)
            self.cell(0, 5.5, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(3)


def _classic_left(inv: Invoice) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    pdf.vendor_block(inv)
    pdf.ln(4)
    pdf.line_text("INVOICE", h=10, size=20, bold=True)
    for _, label, value in inv.header_pairs():
        if value:
            pdf.pair(label, value)
    pdf.ln(3)
    pdf.buyer_block(inv)
    pdf.items_table(inv)
    pdf.totals_block(inv)
    return pdf


def _right_header(inv: Invoice) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    top = pdf.get_y()
    pdf.vendor_block(inv, size=17)
    below_vendor = pdf.get_y()
    pdf.set_y(top)
    pdf.line_text("INVOICE", h=10, size=22, bold=True, align="R")
    for _, label, value in inv.header_pairs():
        if value:
            pdf.line_text(f"{label} {value}", h=5.5, size=10, align="R")
    pdf.set_y(max(below_vendor, pdf.get_y()) + 6)
    pdf.buyer_block(inv)
    pdf.items_table(inv)
    pdf.totals_block(inv)
    return pdf


def _table_first(inv: Invoice) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    pdf.line_text(f"{inv.fields['vendor_name']}  |  Invoice", h=8, size=13, bold=True)
    pdf.ln(2)
    pdf.items_table(inv)
    pdf.totals_block(inv)
    pdf.line_text("Details", h=7, size=11, bold=True)
    pairs = [(label, value) for _, label, value in inv.header_pairs() if value]
    if inv.fields["vendor_tax_id"]:
        pairs.append((inv.label("vendor_tax_id"), inv.fields["vendor_tax_id"]))
    if inv.fields["buyer_name"]:
        pairs.append((inv.label("buyer_name"), inv.fields["buyer_name"]))
    for label, value in pairs:
        pdf.pair(label, value)
    pdf.ln(2)
    for line in inv.vendor_address:
        pdf.line_text(line, h=5, size=9)
    return pdf


def _two_column(inv: Invoice) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    pdf.line_text("TAX INVOICE", h=11, size=18, bold=True, align="C")
    pdf.ln(2)
    top = pdf.get_y()
    pdf.line_text("From:", h=5.5, size=9, bold=True)
    pdf.vendor_block(inv, size=12)
    pdf.ln(3)
    pdf.buyer_block(inv)
    left_end = pdf.get_y()
    pdf.set_y(top)
    for _, label, value in inv.header_pairs():
        if value:
            pdf.pair(label, value, label_w=38, x=112)
    pdf.set_y(max(left_end, pdf.get_y()) + 4)
    pdf.items_table(inv)
    pdf.totals_block(inv)
    return pdf


def _receipt(inv: Invoice) -> Sheet:
    pdf = Sheet(width_mm=90, height_mm=250)
    pdf.set_margins(6, 8, 6)
    pdf.add_page()
    pdf.line_text(inv.fields["vendor_name"], h=6, size=10, bold=True, align="C")
    for line in inv.vendor_address:
        pdf.line_text(line, h=4, size=7.5, align="C")
    if inv.fields["vendor_tax_id"]:
        pdf.line_text(f"{inv.label('vendor_tax_id')} {inv.fields['vendor_tax_id']}", h=4, size=7.5, align="C")
    pdf.ln(2)
    pdf.line_text("RECEIPT / INVOICE", h=6, size=10, bold=True, align="C")
    for _, label, value in inv.header_pairs():
        if value:
            pdf.line_text(f"{label} {value}", h=4.5, size=8)
    if inv.fields["buyer_name"]:
        pdf.line_text(f"{inv.label('buyer_name')} {inv.fields['buyer_name']}", h=4.5, size=8)
    pdf.line_text("-" * 48, h=4, size=8)
    half = (pdf.w - 12) / 2
    for desc, qty, price, amount in inv.item_rows():
        pdf.line_text(desc, h=4.5, size=8)
        pdf.font(8)
        pdf.cell(half, 4.5, f"  {qty} x {price}")
        pdf.cell(half, 4.5, amount, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.line_text("-" * 48, h=4, size=8)
    for label, value in inv.totals():
        pdf.font(9, bold=label == inv.label("total"))
        pdf.cell(half, 5, label)
        pdf.cell(half, 5, value, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.line_text("Thank you for your business", h=4, size=7.5, align="C")
    return pdf


def _box(pdf: Sheet, x: float, y: float, w: float, label: str, value: str, h: float = 13) -> None:
    """One bordered form box: small label on top, the value below it (absent fields leave it empty)."""
    pdf.rect(x, y, w, h)
    pdf.set_xy(x + 1.5, y + 1)
    pdf.font(7, bold=True)
    pdf.cell(w - 3, 4, label.rstrip(":"))
    pdf.set_xy(x + 1.5, y + 6)
    pdf.font(10.5)
    pdf.cell(w - 3, 5.5, value)


def _boxed_form(inv: Invoice) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    pdf.line_text("INVOICE FORM", h=10, size=16, bold=True)
    pairs = {name: (label, value) for name, label, value in inv.header_pairs()}
    y = pdf.get_y() + 2
    rows = [
        ["invoice_number", "issue_date", "due_date"],
        ["po_number", "payment_terms", "currency"],
    ]
    for row in rows:
        for col, name in enumerate(row):
            label, value = pairs[name]
            if name == "currency" and inv.style.currency_mode != "label":
                label, value = inv.style.labels["currency"], ""
            _box(pdf, 10 + col * 63.3, y, 63.3, label, value)
        y += 13
    _box(pdf, 10, y, 110, "Vendor", inv.fields["vendor_name"])
    _box(pdf, 120, y, 80, inv.label("vendor_tax_id"), inv.fields["vendor_tax_id"] or "")
    y += 13
    _box(pdf, 10, y, 190, inv.label("buyer_name"), inv.fields["buyer_name"] or "")
    pdf.set_y(y + 18)
    pdf.items_table(inv)
    y = pdf.get_y()
    for label, value in inv.totals():
        _box(pdf, 120, y, 80, label, value, h=12)
        y += 12
    pdf.set_y(y + 4)
    for line in inv.vendor_address:
        pdf.line_text(line, h=5, size=9)
    return pdf


_DRAW = {
    "classic_left": _classic_left,
    "right_header": _right_header,
    "table_first": _table_first,
    "two_column": _two_column,
    "receipt": _receipt,
    "boxed_form": _boxed_form,
}


def render_invoice(inv: Invoice, password: str | None = None) -> bytes:
    """Draw the invoice as a one-page text PDF. With a password, the PDF cannot be opened without it."""
    pdf = _DRAW[inv.layout](inv)
    pdf.set_title(f"SYNTHETIC invoice {inv.doc_id}")
    if password:
        pdf.set_encryption(owner_password=password + "-owner", user_password=password)
    return bytes(pdf.output())


def render_letter(rng: random.Random, sender: str) -> bytes:
    """A SYNTHETIC vendor letter: business text that is NOT an invoice (should classify as unknown)."""
    pdf = Sheet()
    pdf.add_page()
    pdf.line_text(sender, h=8, size=14, bold=True)
    for line in fakes.address(rng):
        pdf.line_text(line, h=5, size=9)
    pdf.ln(8)
    pdf.line_text(f"Dear {fakes.person(rng)},", h=7, size=11)
    pdf.ln(2)
    topic = rng.choice(
        (
            "we are moving to a new warehouse and our delivery days will change from next month.",
            "our customer service team now answers calls from 8 am to 6 pm on weekdays.",
            "we have updated our privacy notice and want to tell you what changed.",
            "thank you for meeting us last week; this letter confirms the points we discussed.",
            "our new product catalogue is attached and our sales team is happy to help.",
        )
    )
    body = (
        f"We are writing to let you know that {topic} Nothing changes in your account and there is nothing "
        "you need to do. If you have questions, please reply to this letter or call our office. "
        "We value working with you and look forward to the coming season."
    )
    pdf.font(11)
    pdf.multi_cell(0, 6, body)
    pdf.ln(8)
    pdf.line_text("Kind regards,", h=6, size=11)
    pdf.line_text(fakes.person(rng), h=6, size=11, bold=True)
    pdf.line_text("Customer Relations", h=6, size=10)
    pdf.set_title("SYNTHETIC vendor letter")
    return bytes(pdf.output())

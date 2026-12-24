"""SYNTHETIC test documents drawn with fpdf2, each with its answer key. Every name and number is made up.

INVOICE (answer key) ──▶ invoice_pdf(layout)  3 text-PDF layouts of the same values
                     ──▶ scan_png / scan_pdf   page rendered, tilted, noisy (an office scan)
claim_form_pdf(), policy_pdf() (2 pages), medical_report_pdf(), vendor_letter_pdf(), password_pdf()
"""

from __future__ import annotations

import io
import random
from datetime import UTC, datetime

from fpdf import FPDF
from PIL import Image, ImageFilter

INVOICE: dict = {
    "vendor_name": "Kestrel Office Supply Ltd",
    "vendor_tax_id": "EX-55-0192",
    "invoice_number": "KOS-20431",
    "issue_date": "2026-12-02",
    "due_date": "2027-01-01",
    "buyer_name": "Harbor & Pine Distribution",
    "currency": "USD",
    "line_items": [
        {"description": "Copy paper, 10 reams", "quantity": 10.0, "unit_price": 42.5, "amount": 425.0},
        {"description": "Desk lamp", "quantity": 2.0, "unit_price": 192.0, "amount": 384.0},
        {"description": "Task chair, grey", "quantity": 4.0, "unit_price": 189.0, "amount": 756.0},
    ],
    "subtotal": 1565.0,
    "tax": 125.2,
    "total": 1690.2,
    "payment_terms": "Net 30",
    "po_number": "PO-7781",
    "tax_rate": 8.0,
}

CLAIM = {
    "claim_number": "CLM-2026-0457",
    "policy_number": "POL-883214",
    "claimant_name": "Maria Sampleton",
    "incident_date": "2026-11-14",
    "incident_description": "Rear bumper damaged in a car park collision",
    "claimed_amount": 2340.5,
    "contact_phone": "555-0142",
}

POLICY = {
    "policy_number": "POL-883214",
    "policyholder_name": "Maria Sampleton",
    "period_start": "2026-01-01",
    "period_end": "2026-12-31",
    "coverage_limit": 25000.0,
    "excess": 500.0,
    "insurer_name": "Pretend Mutual Insurance",
}

MEDICAL = {
    "patient_name": "Ravi Placeholder",
    "report_date": "2026-11-20",
    "provider_name": "Imaginary Health Centre",
    "diagnosis": "Sprained left wrist",
    "treatment": "Splint and rest for two weeks",
    "total_charges": 380.0,
}

_DATE = datetime(2026, 12, 1, tzinfo=UTC)


class _Pdf(FPDF):
    def __init__(self) -> None:
        super().__init__(unit="mm", format="A4")
        self.set_creation_date(_DATE)
        self.set_auto_page_break(auto=True, margin=15)
        self.add_page()

    def text_line(self, text: str, size: float = 10, bold: bool = False, h: float = 6, align: str = "L") -> None:
        self.set_font("Helvetica", "B" if bold else "", size)
        self.cell(0, h, text, align=align, new_x="LMARGIN", new_y="NEXT")

    def pair(self, label: str, value: str, x: float = 10, label_w: float = 45) -> None:
        self.set_x(x)
        self.set_font("Helvetica", "B", 10)
        self.cell(label_w, 6, label)
        self.set_font("Helvetica", "", 10)
        self.cell(0, 6, value, new_x="LMARGIN", new_y="NEXT")

    def done(self) -> bytes:
        return bytes(self.output())


def _items_table(pdf: _Pdf, header: tuple[str, str, str, str]) -> None:
    widths = (95, 20, 35, 40)
    pdf.set_font("Helvetica", "B", 10)
    for w, head, align in zip(widths, header, "LRRR", strict=True):
        pdf.cell(w, 7, head, border=1, align=align)
    pdf.ln()
    pdf.set_font("Helvetica", "", 10)
    for it in INVOICE["line_items"]:
        cells = (it["description"], f"{it['quantity']:g}", f"{it['unit_price']:,.2f}", f"{it['amount']:,.2f}")
        for w, cell, align in zip(widths, cells, "LRRR", strict=True):
            pdf.cell(w, 6.5, cell, border=1, align=align)
        pdf.ln()
    pdf.ln(3)


def _totals(pdf: _Pdf, labels: tuple[str, str, str]) -> None:
    for label, value in zip(labels, ("1,565.00", "125.20", "USD 1,690.20"), strict=True):
        pdf.set_x(120)
        pdf.set_font("Helvetica", "B" if label == labels[2] else "", 10)
        pdf.cell(40, 6.5, label)
        pdf.cell(40, 6.5, value, align="R", new_x="LMARGIN", new_y="NEXT")


def invoice_pdf(layout: str = "classic") -> bytes:
    """The same invoice in three layouts: label column + value column, right-aligned header, boxed form."""
    pdf = _Pdf()
    if layout == "classic":
        pdf.text_line(INVOICE["vendor_name"], size=16, bold=True, h=9)
        pdf.text_line("12 Harbor Road, Faketown 10001", size=9, h=5)
        pdf.text_line("Tax ID: EX-55-0192", size=9, h=5)
        pdf.ln(4)
        pdf.text_line("INVOICE", size=20, bold=True, h=10)
        for label, value in [
            ("Invoice No:", "KOS-20431"),
            ("Invoice Date:", "02 Dec 2026"),
            ("Due Date:", "01/01/2027"),
            ("PO Number:", "PO-7781"),
            ("Terms:", "Net 30"),
        ]:
            pdf.pair(label, value)
        pdf.ln(3)
        pdf.text_line("Bill To:", bold=True)
        pdf.text_line(INVOICE["buyer_name"])
        pdf.text_line("4 Pine Street, Sampleburg 20202", size=9)
        pdf.ln(3)
        _items_table(pdf, ("Description", "Qty", "Unit Price", "Amount"))
        _totals(pdf, ("Subtotal", "Tax (8%)", "Total Due"))
    elif layout == "right":
        top = pdf.get_y()
        pdf.text_line(INVOICE["vendor_name"], size=17, bold=True, h=9)
        pdf.text_line("VAT No. EX-55-0192", size=9, h=5)
        pdf.set_y(top)
        pdf.text_line("TAX INVOICE", size=22, bold=True, h=10, align="R")
        for text in [
            "Invoice # KOS-20431",
            "Date of issue: 2026-12-02",
            "Pay by: January 1, 2027",
            "P.O. # PO-7781",
            "Payment terms: Net 30",
        ]:
            pdf.text_line(text, align="R", h=5.5)
        pdf.ln(6)
        pdf.text_line("Billed to: Harbor & Pine Distribution")
        pdf.ln(3)
        _items_table(pdf, ("Item", "Quantity", "Rate", "Line Total"))
        _totals(pdf, ("Sub-total", "VAT 8%", "Balance due"))
    elif layout == "boxed":
        pdf.text_line("INVOICE FORM", size=16, bold=True, h=10)
        boxes = [
            [("Invoice No", "KOS-20431"), ("Date", "12/02/2026"), ("Due Date", "01.01.2027")],
            [("PO Number", "PO-7781"), ("Terms", "Net 30"), ("Currency", "USD")],
        ]
        y = pdf.get_y() + 2
        for row in boxes:
            for col, (label, value) in enumerate(row):
                _box(pdf, 10 + col * 63.3, y, 63.3, label, value)
            y += 13
        _box(pdf, 10, y, 110, "Vendor", INVOICE["vendor_name"])
        _box(pdf, 120, y, 80, "VAT Reg. No.", "EX-55-0192")
        y += 13
        _box(pdf, 10, y, 190, "Customer", INVOICE["buyer_name"])
        pdf.set_y(y + 18)
        _items_table(pdf, ("Details", "Units", "Price", "Total"))
        _totals(pdf, ("Net amount", "Tax (8%)", "Amount Due"))
    else:
        raise ValueError(layout)
    return pdf.done()


def _box(pdf: _Pdf, x: float, y: float, w: float, label: str, value: str, h: float = 13) -> None:
    pdf.rect(x, y, w, h)
    pdf.set_xy(x + 1.5, y + 1)
    pdf.set_font("Helvetica", "B", 7)
    pdf.cell(w - 3, 4, label)
    pdf.set_xy(x + 1.5, y + 6)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.cell(w - 3, 5.5, value)


def claim_form_pdf() -> bytes:
    pdf = _Pdf()
    pdf.text_line("Pretend Mutual Insurance", size=14, bold=True, h=8)
    pdf.text_line("MOTOR CLAIM FORM", size=18, bold=True, h=10)
    for label, value in [
        ("Claim number:", CLAIM["claim_number"]),
        ("Policy number:", CLAIM["policy_number"]),
        ("Claimant name:", CLAIM["claimant_name"]),
        ("Date of incident:", "11/14/2026"),
        ("Contact phone:", CLAIM["contact_phone"]),
    ]:
        pdf.pair(label, value)
    pdf.ln(2)
    pdf.text_line("Description of incident:", bold=True)
    pdf.text_line(CLAIM["incident_description"])
    pdf.ln(2)
    pdf.pair("Amount claimed:", "$2,340.50")
    pdf.text_line("I declare that the information above is true. Signed: M. Sampleton")
    return pdf.done()


def policy_pdf() -> bytes:
    """Two pages: the schedule with the numbers, then the wording."""
    pdf = _Pdf()
    pdf.text_line(POLICY["insurer_name"], size=16, bold=True, h=9)
    pdf.text_line("POLICY SCHEDULE - Certificate of insurance", size=13, bold=True, h=8)
    for label, value in [
        ("Policy number:", POLICY["policy_number"]),
        ("Policyholder:", POLICY["policyholder_name"]),
        ("Period start:", "1 January 2026"),
        ("Period end:", "31 December 2026"),
        ("Coverage limit:", "$25,000.00"),
        ("Excess:", "$500.00"),
        ("Premium:", "$612.00"),
    ]:
        pdf.pair(label, value)
    pdf.add_page()
    pdf.text_line("Policy wording", size=13, bold=True, h=8)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(
        0,
        6,
        "This policy covers accidental damage to the insured vehicle during the period of "
        "insurance, up to the limit of liability shown in the schedule, less the excess.",
    )
    return pdf.done()


def medical_report_pdf() -> bytes:
    pdf = _Pdf()
    pdf.text_line(MEDICAL["provider_name"], size=15, bold=True, h=9)
    pdf.text_line("MEDICAL REPORT", size=16, bold=True, h=10)
    for label, value in [
        ("Patient name:", MEDICAL["patient_name"]),
        ("Date of visit:", "Nov 20, 2026"),
        ("Attending physician:", "Dr. Lena Mockford"),
        ("Diagnosis:", MEDICAL["diagnosis"]),
        ("Treatment:", MEDICAL["treatment"]),
        ("Total charges:", "$380.00"),
    ]:
        pdf.pair(label, value)
    return pdf.done()


def vendor_letter_pdf() -> bytes:
    pdf = _Pdf()
    pdf.text_line("Kestrel Office Supply Ltd", size=14, bold=True, h=8)
    pdf.text_line("12 Harbor Road, Faketown 10001", size=9, h=5)
    pdf.ln(8)
    pdf.text_line("Dear Alex Placeholder,", size=11)
    pdf.set_font("Helvetica", "", 11)
    pdf.multi_cell(
        0,
        6,
        "We are moving to a new warehouse and our delivery days will change from next month. "
        "Nothing changes in your account and there is nothing you need to do. Kind regards.",
    )
    return pdf.done()


def password_pdf() -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(invoice_pdf())))
    writer.encrypt(user_password="open-sesame", owner_password="owner-sesame")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def scan_image(pdf: bytes, tilt: float = -2.0, seed: int = 7) -> Image.Image:
    """Page 1 rendered at 200 dpi, tilted, blurred a little, with dust: an office scan."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    img = doc[0].render(scale=200 / 72).to_pil().convert("L")
    doc.close()
    img = img.rotate(tilt, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    rng = random.Random(seed)
    pixels = img.load()
    for _ in range(1500):
        pixels[rng.randrange(img.width), rng.randrange(img.height)] = rng.randrange(0, 120)
    return img.convert("RGB")


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def image_only_pdf(img: Image.Image) -> bytes:
    """A PDF with the picture of a page and no text layer, as most scanners make."""
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=200.0)
    return buf.getvalue()

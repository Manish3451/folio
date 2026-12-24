"""Made-up names and printed wordings for the SYNTHETIC documents.

Every company and person here is invented on purpose and sounds invented ("Pretendco", "Sampleton"),
so nobody can mistake a generated file for a real one. Wordings vary because real invoices do:
the same field is printed as "Invoice No:", "Inv. No." or "Bill number" depending on who sent it.
"""

from __future__ import annotations

import random

STAMP = "SYNTHETIC SAMPLE - NOT A REAL DOCUMENT"
FOOTER = "Generated for the Folio evaluation. Every company, person and number on this page is made up."

_VENDOR_HEADS = (
    "Pretendco",
    "Makebelieve",
    "Imaginary",
    "Notreal",
    "Fictitious",
    "Sampleton",
    "Fakely",
    "Placeholder",
    "Mockford",
    "Exampleton",
)
_VENDOR_TRADES = (
    "Office Supply",
    "Industrial Parts",
    "Catering",
    "Print Works",
    "Cleaning Services",
    "IT Services",
    "Packaging",
    "Electrical",
    "Courier",
    "Furniture",
)
_SUFFIXES = ("Ltd", "LLC", "GmbH", "Pvt Ltd", "Inc", "Co")
_BUYERS = (
    "Example Retail Group",
    "Placeholder Hospitality Ltd",
    "Demo Logistics Inc",
    "Sampleville Clinic",
    "Testbed Manufacturing Co",
    "Mockup Media LLC",
)
_STREETS = ("Nowhere Lane", "Imaginary Road", "Sample Street", "Fiction Avenue", "Pretend Park")
_CITIES = ("Faketown", "Sampleburg", "Notaville", "Mockport", "Example City")

FIRST_NAMES = ("Alex", "Sam", "Jordan", "Priya", "Ravi", "Maria", "Chen", "Fatima", "Omar", "Lena")
LAST_NAMES = ("Placeholder", "Sampleton", "Fakename", "Notreal", "Mockford", "Exampleson", "Testwell")
INSURERS = ("Pretend Mutual Insurance", "Notreal Assurance Co", "Makebelieve General Insurance")
CLINICS = ("Sampleton Community Clinic", "Imaginary Health Centre", "Notreal Medical Group")
REPAIRERS = ("Fakely Auto Body Repairs", "Mockford Motor Works", "Pretendco Glass and Panel")

ITEMS = (
    "A4 copy paper, 5 reams",
    "Toner cartridge black",
    "Desk chair, mesh back",
    "Network switch 24 port",
    "Monthly cleaning service",
    "Catering lunch for 20",
    "Courier delivery, same day",
    "Cardboard boxes, large",
    "LED panel light",
    "Consulting hours",
    "Software support plan",
    "Business cards, 500",
    "Shelving unit, steel",
    "Extension cable 10m",
    "Printer maintenance visit",
)

# Field label wordings, per field. The answer key never depends on which one was printed.
LABELS: dict[str, tuple[str, ...]] = {
    "invoice_number": ("Invoice No:", "Invoice #", "Inv. No.", "Bill number:", "Invoice Number:", "Document No."),
    "issue_date": ("Date:", "Invoice Date:", "Issue date:", "Date of issue:", "Billing date:"),
    "due_date": ("Due Date:", "Payment due:", "Due by:", "Pay by:"),
    "po_number": ("PO Number:", "P.O. #", "Purchase Order:", "Your order ref:"),
    "vendor_tax_id": ("Tax ID:", "VAT No.", "GSTIN:", "EIN:", "VAT Reg. No."),
    "payment_terms": ("Terms:", "Payment terms:"),
    "buyer_name": ("Bill To:", "Billed to:", "Customer:", "Sold to:"),
    "subtotal": ("Subtotal", "Sub-total", "Net amount", "Total before tax"),
    "tax": ("Tax", "VAT", "GST", "Sales tax"),
    "total": ("Total", "Total Due", "Amount Due", "Grand Total", "Balance due"),
    "currency": ("Currency:",),
}
TERMS = ("Net 30", "Net 15", "Net 60", "Due on receipt", "2/10 Net 30")
CURRENCIES = ("USD", "EUR", "GBP", "INR", "CAD")
TAX_RATES = (5.0, 8.25, 10.0, 18.0, 20.0)

# strftime patterns. Slash dates are always US month/day: we never print an ambiguous day/month slash date.
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d.%m.%Y", "%d %b %Y", "%B %d, %Y", "%d %B %Y")


def vendor_name(rng: random.Random) -> str:
    return f"{rng.choice(_VENDOR_HEADS)} {rng.choice(_VENDOR_TRADES)} {rng.choice(_SUFFIXES)}"


def buyer_name(rng: random.Random) -> str:
    return rng.choice(_BUYERS)


def person(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"


def address(rng: random.Random) -> list[str]:
    return [f"{rng.randint(1, 999)} {rng.choice(_STREETS)}", f"{rng.choice(_CITIES)} {rng.randint(10000, 99999)}"]


def tax_id(rng: random.Random) -> str:
    style = rng.randrange(3)
    if style == 0:
        return f"{rng.randint(10, 99)}-{rng.randint(1000000, 9999999)}"
    if style == 1:
        return f"GB{rng.randint(100000000, 999999999)}"
    return f"{rng.randint(10, 37)}ABCDE{rng.randint(1000, 9999)}F1Z{rng.randint(1, 9)}"


def fake_phone(rng: random.Random) -> str:
    """555-01xx numbers are reserved for fiction in North America."""
    return f"555-01{rng.randint(10, 99)}"

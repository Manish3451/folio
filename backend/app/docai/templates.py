"""Built-in document types every org can start from. Plain data: an admin edits a copy in the UI.

    TEMPLATES["invoice"] ─▶ DocSchema(fields=[vendor_name, invoice_number, ... line_items, total])
    TEMPLATE_SETS["insurance_claim"] ─▶ the four types a claims desk needs, seeded at onboarding

What each part is for:
- labels       printed words that come right before a value ("Invoice No:"), for the free rules
- keywords     words that suggest the document type, for the free classifier
- description  what a paid model is told the field means
Field names are fixed: the eval, the checks and the UI rely on them.
"""

from __future__ import annotations

from app.domain.schema import DocSchema, FieldSpec


def _f(name: str, type_: str = "text", required: bool = False, description: str = "", **kw) -> FieldSpec:
    return FieldSpec(name=name, type=type_, required=required, description=description, **kw)  # type: ignore[arg-type]


INVOICE = DocSchema(
    doc_type="invoice",
    title="Invoice",
    description="A bill from a vendor asking the buyer to pay for goods or services.",
    keywords=[
        "invoice",
        "tax invoice",
        "invoice number",
        "invoice no",
        "bill to",
        "billed to",
        "due date",
        "payment terms",
        "subtotal",
        "amount due",
        "balance due",
        "unit price",
        "qty",
        "remit to",
        "receipt",
        "total",
        "tax",
        "vat",
        "net amount",
        "line total",
        "quantity",
        "pay by",
        "po number",
        "purchase order",
        "document no",
        "invoice date",
    ],  # fmt: skip
    fields=[
        _f(
            "vendor_name",
            required=True,
            description="Company that issued the invoice (the seller)",
            labels=["vendor", "vendor name", "from", "supplier", "seller", "billed by", "sold by"],
            letterhead=True,
        ),  # fmt: skip
        _f(
            "vendor_tax_id",
            description="The vendor's tax or VAT registration number",
            labels=[
                "tax id",
                "vat no",
                "vat number",
                "vat reg no",
                "vat registration no",
                "gstin",
                "ein",
                "tax number",
                "abn",
                "tin",
            ],
        ),  # fmt: skip
        _f(
            "invoice_number",
            required=True,
            description="The invoice's own number or id",
            labels=[
                "invoice number",
                "invoice no",
                "invoice #",
                "inv no",
                "inv #",
                "bill number",
                "bill no",
                "document no",
                "invoice id",
                "invoice",
            ],
        ),  # fmt: skip
        _f(
            "issue_date",
            "date",
            True,
            "Date the invoice was issued",
            labels=["invoice date", "issue date", "date of issue", "billing date", "issued", "date"],
        ),
        _f(
            "due_date",
            "date",
            description="Date by which payment is due",
            labels=["due date", "payment due", "due by", "pay by", "due"],
        ),
        _f(
            "buyer_name",
            description="Customer the invoice is addressed to",
            labels=["bill to", "billed to", "customer", "sold to", "invoice to", "client"],
        ),
        _f(
            "currency",
            description="Three-letter currency code, only when printed as its own field",
            labels=["currency"],
        ),
        _f(
            "line_items",
            "table",
            description="One row per billed item",
            labels=["description", "item"],
            columns=[
                _f(
                    "description",
                    description="What was billed",
                    labels=["description", "item", "details", "product", "service"],
                ),
                _f("quantity", "number", description="How many units", labels=["qty", "quantity", "units", "hours"]),
                _f(
                    "unit_price",
                    "money",
                    description="Price of one unit",
                    labels=["unit price", "unit cost", "price", "rate"],
                ),
                _f(
                    "amount",
                    "money",
                    description="Line total: quantity times unit price",
                    labels=["amount", "line total", "total", "ext price"],
                ),
            ],
        ),  # fmt: skip
        _f(
            "subtotal",
            "money",
            description="Sum of the line items before tax",
            labels=["subtotal", "sub total", "sub-total", "net amount", "total before tax"],
        ),
        _f(
            "tax",
            "money",
            description="Tax or VAT amount",
            labels=["tax", "vat", "gst", "sales tax", "tax amount", "vat amount"],
        ),
        _f(
            "total",
            "money",
            True,
            "Total amount to pay, tax included",
            labels=["total", "total due", "amount due", "grand total", "balance due", "invoice total", "total amount"],
        ),  # fmt: skip
        _f("payment_terms", description="Payment terms such as Net 30", labels=["payment terms", "terms"]),
        _f(
            "po_number",
            description="The buyer's purchase order number",
            labels=[
                "po number",
                "po #",
                "po no",
                "p.o. #",
                "p.o. number",
                "purchase order",
                "your order ref",
                "order ref",
            ],
        ),  # fmt: skip
        _f(
            "tax_rate",
            "number",
            description="Tax rate in percent (8 means 8%)",
            labels=["tax rate", "vat rate", "tax", "vat", "gst", "sales tax"],
        ),
    ],
)

CLAIM_FORM = DocSchema(
    doc_type="claim_form",
    title="Claim form",
    description="A form a policyholder fills in to claim money from an insurer after an incident.",
    keywords=[
        "claim form",
        "claim number",
        "claim no",
        "claimant",
        "date of incident",
        "incident date",
        "date of loss",
        "description of incident",
        "amount claimed",
        "notice of loss",
    ],  # fmt: skip
    fields=[
        _f(
            "claim_number",
            required=True,
            description="The claim's reference number",
            labels=["claim number", "claim no", "claim #", "claim reference", "claim ref"],
        ),
        _f(
            "policy_number",
            required=True,
            description="Number of the insurance policy the claim is made under",
            labels=["policy number", "policy no", "policy #"],
        ),
        _f(
            "claimant_name",
            required=True,
            description="Person making the claim",
            labels=["claimant name", "claimant", "name of claimant", "policyholder", "insured name"],
        ),
        _f(
            "incident_date",
            "date",
            True,
            "Date the incident (loss) happened",
            labels=["incident date", "date of incident", "date of loss", "loss date", "date of accident"],
        ),
        _f(
            "incident_description",
            description="What happened, in the claimant's words",
            labels=[
                "incident description",
                "description of incident",
                "what happened",
                "description of loss",
                "description",
            ],
        ),  # fmt: skip
        _f(
            "claimed_amount",
            "money",
            True,
            "Total amount the claimant asks for",
            labels=["claimed amount", "amount claimed", "claim amount", "total claimed"],
        ),
        _f(
            "contact_phone",
            description="Claimant's phone number",
            labels=["contact phone", "phone", "telephone", "mobile", "contact number"],
        ),
    ],
)

POLICY = DocSchema(
    doc_type="policy",
    title="Insurance policy",
    description="The policy schedule: who is insured, for what period, and up to which limit.",
    keywords=[
        "policy schedule",
        "certificate of insurance",
        "policyholder",
        "period of insurance",
        "policy period",
        "coverage",
        "limit of liability",
        "excess",
        "deductible",
        "insurer",
        "premium",
    ],  # fmt: skip
    fields=[
        _f(
            "policy_number",
            required=True,
            description="The policy's number",
            labels=["policy number", "policy no", "policy #", "certificate no"],
        ),
        _f(
            "policyholder_name",
            required=True,
            description="Person or company the policy insures",
            labels=["policyholder name", "policyholder", "insured name", "name of insured", "insured"],
        ),
        _f(
            "period_start",
            "date",
            True,
            "First day of cover",
            labels=["period start", "start date", "effective date", "cover from", "valid from", "from"],
        ),
        _f(
            "period_end",
            "date",
            True,
            "Last day of cover",
            labels=[
                "period end",
                "end date",
                "expiry date",
                "expiration date",
                "cover to",
                "valid to",
                "valid until",
                "to",
            ],
        ),  # fmt: skip
        _f(
            "coverage_limit",
            "money",
            description="Most the insurer pays for one claim",
            labels=["coverage limit", "limit of liability", "sum insured", "limit of cover", "cover limit", "limit"],
        ),  # fmt: skip
        _f(
            "excess",
            "money",
            description="Amount the policyholder pays first on each claim",
            labels=["excess", "deductible"],
        ),
        _f(
            "insurer_name",
            description="Insurance company that issued the policy",
            labels=["insurer", "insurer name", "underwritten by", "issued by"],
            letterhead=True,
        ),
    ],
)

MEDICAL_REPORT = DocSchema(
    doc_type="medical_report",
    title="Medical report",
    description="A clinician's report on a patient's visit, diagnosis and treatment.",
    keywords=[
        "medical report",
        "patient",
        "diagnosis",
        "treatment",
        "clinic",
        "physician",
        "doctor",
        "date of visit",
        "examination",
        "prescribed",
        "medical",
    ],  # fmt: skip
    fields=[
        _f(
            "patient_name",
            required=True,
            description="The patient's full name",
            labels=["patient name", "patient", "name of patient"],
        ),
        _f(
            "report_date",
            "date",
            True,
            "Date of the report or visit",
            labels=["report date", "date of report", "date of visit", "visit date", "examination date", "date"],
        ),
        _f(
            "provider_name",
            description="Clinic or hospital that wrote the report (its letterhead), not the individual doctor",
            labels=["provider", "provider name", "clinic", "hospital", "facility"],
            letterhead=True,
        ),  # fmt: skip
        _f("diagnosis", description="What the clinician found", labels=["diagnosis", "findings", "assessment"]),
        _f(
            "treatment",
            description="What was done or prescribed",
            labels=["treatment", "treatment given", "plan", "prescribed"],
        ),
        _f(
            "total_charges",
            "money",
            description="Total billed for the visit",
            labels=["total charges", "total charge", "charges", "amount billed", "total fee", "fees"],
        ),
    ],
)

TEMPLATES: dict[str, DocSchema] = {s.doc_type: s for s in (INVOICE, CLAIM_FORM, POLICY, MEDICAL_REPORT)}

TEMPLATE_SETS: dict[str, list[str]] = {
    "invoice": ["invoice"],
    "insurance_claim": ["claim_form", "policy", "medical_report", "invoice"],
    "blank": [],
}

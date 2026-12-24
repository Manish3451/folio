"""SYNTHETIC insurance claim packets: claim form + policy + 1-2 repair/medical invoices + medical report.

    packet = one claim ──▶ facts (claimant, policy, incident, invoices) ──▶ 4-5 PDFs + answer key

Some packets get ONE planted cross-document mismatch, e.g. the claim form quotes a policy number that is
not the one on the policy. Each document is fine on its own; only comparing documents shows the
problem. That is what the case checks (app/verify/case.py) are for, and what this dataset scores.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from eval import fakes
from eval.invoices import LAYOUTS, Invoice, Sheet, make_invoice, render_invoice

MISMATCH_KINDS = (
    "policy_number_mismatch",
    "claimant_mismatch",
    "incident_out_of_period",
    "claimed_not_invoices",
    "over_limit",
)
# The case rule that should fail for each planted mismatch (rule names from CONTRACTS).
MISMATCH_RULE = {
    "policy_number_mismatch": "case.policy_number_match",
    "claimant_mismatch": "case.claimant_match",
    "incident_out_of_period": "case.incident_in_period",
    "claimed_not_invoices": "case.claimed_equals_invoices",
    "over_limit": "case.within_limit",
}
INCIDENTS = (
    "Rear-ended at a traffic light on Sample Street. Rear bumper and boot lid damaged.",
    "Side collision in the Notaville car park. Driver door dented.",
    "Hit a pothole on Imaginary Road. Front wheel and suspension damaged.",
    "Slipped on a wet floor at the Faketown market and injured the left wrist.",
    "Fell from a ladder while cleaning gutters at home.",
)
DIAGNOSES = (
    "Whiplash injury of the neck",
    "Sprained left wrist",
    "Bruised ribs",
    "Minor concussion",
    "Lower back strain",
)
TREATMENTS = (
    "Physiotherapy, six sessions over three weeks",
    "Wrist splint and two weeks of rest",
    "Pain relief and a follow-up visit in ten days",
    "Observation for 24 hours and a head scan",
)
EXCLUSIONS = (
    "damage caused by racing or speed trials",
    "normal wear and tear",
    "flood damage in a declared flood zone",
    "cosmetic dental work",
    "injuries from extreme sports",
    "personal belongings left in the vehicle",
    "pre-existing back conditions",
    "earthquake damage",
)
REPAIR_ITEMS = (
    "Rear bumper replacement",
    "Paint and refinish",
    "Labour, panel work",
    "Wheel alignment",
    "Front wheel rim",
    "Door skin repair",
)
CLINIC_ITEMS = ("Consultation", "X-ray, two views", "Physiotherapy session", "Wrist splint", "Follow-up visit")


@dataclass
class PacketDoc:
    name: str  # file name inside the packet folder
    doc_type: str  # claim_form | policy | invoice | medical_report
    fields: dict[str, Any]
    pdf: bytes
    pages: int = 1
    # field -> page it is printed on (for the questions' gold page)
    field_pages: dict[str, int] = field(default_factory=dict)


@dataclass
class Packet:
    packet_id: str
    planted: str | None
    docs: list[PacketDoc]
    facts: dict[str, Any]


def _form(title: str, rows: list[tuple[str, str]], sender: str) -> Sheet:
    pdf = Sheet()
    pdf.add_page()
    pdf.line_text(sender, h=8, size=13, bold=True)
    pdf.ln(2)
    pdf.line_text(title, h=10, size=17, bold=True)
    pdf.ln(2)
    for label, value in rows:
        if len(value) > 60:
            pdf.font(10, bold=True)
            pdf.cell(0, 6, label, new_x="LMARGIN", new_y="NEXT")
            pdf.font(10)
            pdf.multi_cell(0, 6, value, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.pair(label, value, label_w=55)
    return pdf


def _money(x: float) -> str:
    return f"{x:,.2f}"


def _date(d: date) -> str:
    return d.strftime("%d %b %Y")


def make_packet(rng: random.Random, packet_id: str, as_of: date, planted: str | None) -> Packet:
    """Draw one claim's facts, then print every document of the packet from them."""
    claimant = fakes.person(rng)
    insurer = rng.choice(fakes.INSURERS)
    policy_number = f"POL-{rng.randint(100000, 999999)}"
    claim_number = f"CLM-{as_of.year}-{rng.randint(10000, 99999)}"
    period_start = as_of - timedelta(days=rng.randint(200, 330))
    period_end = period_start + timedelta(days=364)
    incident_date = period_start + timedelta(days=rng.randint(10, 150))
    if planted == "incident_out_of_period":
        incident_date = period_start - timedelta(days=rng.randint(5, 60))
    incident = rng.choice(INCIDENTS)
    motor = "wrist" not in incident and "ladder" not in incident

    invoices: list[Invoice] = []
    for k in range(rng.randint(1, 2)):
        vendor = rng.choice(fakes.REPAIRERS if motor and k == 0 else fakes.CLINICS)
        items = REPAIR_ITEMS if vendor in fakes.REPAIRERS else CLINIC_ITEMS
        issue = incident_date + timedelta(days=rng.randint(3, 20))
        layout = rng.choice(LAYOUTS[:4])
        invoices.append(
            make_invoice(rng, f"{packet_id}-inv{k + 1}", layout, as_of, vendor=vendor, item_names=items, issue=issue)
        )
    invoice_sum = round(sum(inv.fields["total"] for inv in invoices), 2)
    clinic_total = sum(inv.fields["total"] for inv in invoices if inv.fields["vendor_name"] in fakes.CLINICS)

    claimed = invoice_sum
    if planted == "claimed_not_invoices":
        claimed = round(invoice_sum + rng.randint(150, 900), 2)
    # a clean packet must be within its limit, with room to spare
    limit = float(rng.choice([x for x in (25000, 50000, 100000, 250000) if x >= claimed * 1.2][:3]))
    if planted == "over_limit":
        limit = float(int(invoice_sum * 0.6) // 100 * 100) or round(invoice_sum / 2, 2)
    excess = float(rng.choice((250, 500, 1000)))

    form_policy = policy_number
    if planted == "policy_number_mismatch":
        n, step = int(policy_number[4:]), rng.randint(1, 999)
        form_policy = f"POL-{n + step if n + step <= 999999 else n - step}"
    form_claimant = claimant
    if planted == "claimant_mismatch":
        form_claimant = (
            f"{rng.choice([n for n in fakes.FIRST_NAMES if not claimant.startswith(n)])} {claimant.split()[1]}"
        )
    phone = fakes.fake_phone(rng)

    docs: list[PacketDoc] = []
    claim_fields = {
        "claim_number": claim_number,
        "policy_number": form_policy,
        "claimant_name": form_claimant,
        "incident_date": incident_date.isoformat(),
        "incident_description": incident,
        "claimed_amount": claimed,
        "contact_phone": phone,
    }
    pdf = _form(
        "INSURANCE CLAIM FORM",
        [
            ("Claim Number:", claim_number),
            ("Policy Number:", form_policy),
            ("Claimant Name:", form_claimant),
            ("Date of Incident:", _date(incident_date)),
            ("Description of incident:", incident),
            ("Amount Claimed:", _money(claimed)),
            ("Contact Phone:", phone),
        ],
        insurer,
    )
    docs.append(PacketDoc("d1.pdf", "claim_form", claim_fields, bytes(pdf.output())))

    exclusion = rng.choice(EXCLUSIONS)
    policy_fields = {
        "policy_number": policy_number,
        "policyholder_name": claimant,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "coverage_limit": limit,
        "excess": excess,
        "insurer_name": insurer,
    }
    pdf = _form(
        "POLICY SCHEDULE",
        [
            ("Policy Number:", policy_number),
            ("Policyholder:", claimant),
            ("Period start:", _date(period_start)),
            ("Period end:", _date(period_end)),
            ("Coverage limit:", _money(limit)),
            ("Excess:", _money(excess)),
            ("Insurer:", insurer),
        ],
        insurer,
    )
    pdf.add_page()
    pdf.line_text("Policy wording", h=9, size=14, bold=True)
    pdf.font(10)
    pdf.multi_cell(
        0,
        6,
        f"This policy {policy_number} covers sudden and accidental loss or damage during the period of cover. "
        f"Claims must be reported within 30 days of the incident. Exclusions: this policy does not cover "
        f"{exclusion}. The excess shown in the schedule is paid by the policyholder on every claim.",
    )
    policy_doc = PacketDoc("d2.pdf", "policy", policy_fields, bytes(pdf.output()), pages=2)
    policy_doc.field_pages = {"exclusion": 2}
    docs.append(policy_doc)

    for k, inv in enumerate(invoices):
        docs.append(PacketDoc(f"d{3 + k}.pdf", "invoice", inv.fields, render_invoice(inv)))

    diagnosis, treatment = rng.choice(DIAGNOSES), rng.choice(TREATMENTS)
    report_date = incident_date + timedelta(days=rng.randint(1, 10))
    clinic = rng.choice(fakes.CLINICS)
    report_fields = {
        "patient_name": claimant,
        "report_date": report_date.isoformat(),
        "provider_name": clinic,
        "diagnosis": diagnosis,
        "treatment": treatment,
        "total_charges": round(clinic_total, 2) if clinic_total else None,
    }
    rows = [
        ("Patient Name:", claimant),
        ("Report Date:", _date(report_date)),
        ("Provider:", clinic),
        ("Claim reference:", claim_number),
        ("Diagnosis:", diagnosis),
        ("Treatment:", treatment),
    ]
    if clinic_total:
        rows.append(("Total charges:", _money(clinic_total)))
    pdf = _form("MEDICAL REPORT", rows, clinic)
    docs.append(PacketDoc(f"d{3 + len(invoices)}.pdf", "medical_report", report_fields, bytes(pdf.output())))

    facts = {
        "claim_number": claim_number,
        "policy_number": policy_number,
        "claimant": claimant,
        "exclusion": exclusion,
        "invoice_sum": invoice_sum,
        "claimed": claimed,
        "coverage_limit": limit,
    }
    return Packet(packet_id=packet_id, planted=planted, docs=docs, facts=facts)

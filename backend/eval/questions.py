"""SYNTHETIC questions over the invoice and claim files, each with its gold document, page and answer text.

    "What is the total on invoice INV-2026-0412?"  ──gold──▶ invoices-synthetic/files/doc-007.png, page 1,
                                                              answer "2,592.00"

Recall@K asks: is the gold page among the first K search results? Citation accuracy asks: does the page
an answer cites really contain the answer text? Both need this gold data, and because we printed the
files ourselves we know exactly where every answer is.
"""

from __future__ import annotations

import random
from typing import Any

from eval.claims import Packet
from eval.invoices import Invoice


def _invoice_question(kind: str, inv: Invoice) -> tuple[str, str] | None:
    """(question, answer text) for one invoice, or None when that invoice does not print the needed field."""
    f, num = inv.fields, inv.fields["invoice_number"]
    if kind == "total":
        return f"What is the total amount on invoice {num}?", inv.money(f["total"]) or ""
    if kind == "vendor":
        return f"Which company sent invoice {num}?", f["vendor_name"]
    if kind == "due" and f["due_date"]:
        return f"When is payment due for invoice {num}?", inv.date_text("due_date") or ""
    if kind == "buyer" and f["buyer_name"]:
        return f"Who is invoice {num} billed to?", f["buyer_name"]
    if kind == "po" and f["po_number"]:
        return f"Which vendor invoiced purchase order {f['po_number']}?", f["vendor_name"]
    if kind == "tax_id" and f["vendor_tax_id"]:
        return f"What tax ID does {f['vendor_name']} print on invoice {num}?", f["vendor_tax_id"]
    return None


def _claim_question(kind: str, packet: Packet) -> tuple[str, str, str, int] | None:
    """(question, answer text, packet file name, page) for one claim packet."""
    by_type = {d.doc_type: d for d in packet.docs}
    policy, form, report = by_type["policy"], by_type["claim_form"], by_type["medical_report"]
    pol, clm = policy.fields["policy_number"], form.fields["claim_number"]
    if kind == "excess":
        return f"What is the excess on policy {pol}?", f"{policy.fields['excess']:,.2f}", policy.name, 1
    if kind == "exclusion":
        return f"What does policy {pol} not cover?", packet.facts["exclusion"], policy.name, 2
    if kind == "limit":
        return f"What is the coverage limit of policy {pol}?", f"{policy.fields['coverage_limit']:,.2f}", policy.name, 1
    if kind == "diagnosis":
        return (
            f"What was the diagnosis in the medical report for claim {clm}?",
            report.fields["diagnosis"],
            report.name,
            1,
        )
    if kind == "claimed":
        return f"How much was claimed under claim {clm}?", f"{form.fields['claimed_amount']:,.2f}", form.name, 1
    if kind == "incident":
        return f"What happened in the incident for claim {clm}?", form.fields["incident_description"], form.name, 1
    return None


def make_questions(
    rng: random.Random,
    invoices: list[tuple[Invoice, str]],
    packets: list[tuple[Packet, str]],
    n_invoice: int = 36,
    n_claim: int = 24,
) -> list[dict[str, Any]]:
    """Questions about invoices that print an invoice number and carry no planted error, then about claims.
    `invoices` pairs each Invoice with its file path; `packets` pairs each Packet with its folder path."""
    out: list[dict[str, Any]] = []
    pool = [(inv, path) for inv, path in invoices if inv.fields["invoice_number"] and not inv.planted]
    rng.shuffle(pool)
    kinds = ("total", "vendor", "due", "buyer", "po", "tax_id")
    k = 0
    for inv, path in pool:
        if len([q for q in out if q["about"].startswith("invoice")]) >= n_invoice:
            break
        for step in range(len(kinds)):  # try the next kind in turn, skip kinds this invoice does not print
            kind = kinds[(k + step) % len(kinds)]
            made = _invoice_question(kind, inv)
            if made:
                out.append(
                    {
                        "question": made[0],
                        "answer": made[1],
                        "gold_file": path,
                        "gold_page": 1,
                        "about": f"invoice.{kind}",
                    }
                )
                k += step + 1
                break
    claim_kinds = ("excess", "exclusion", "limit", "diagnosis", "claimed", "incident")
    for i in range(n_claim):
        packet, folder = packets[i % len(packets)]
        kind = claim_kinds[i % len(claim_kinds)]
        made = _claim_question(kind, packet)
        if made:
            question, answer, name, page = made
            out.append(
                {
                    "question": question,
                    "answer": answer,
                    "gold_file": f"{folder}/{name}",
                    "gold_page": page,
                    "about": f"claim.{kind}",
                }
            )
    for n, q in enumerate(out, start=1):
        q["id"] = f"q{n:02d}"
        q["synthetic"] = True
    return out

"""The generator: same seed = same files, and the answer key matches what is printed in the files."""

from __future__ import annotations

import hashlib
import io
import json
import random
from datetime import date
from pathlib import Path

import pypdf
import pytest

from eval.generate import generate
from eval.invoices import ERROR_KINDS, LAYOUTS, make_invoice, render_invoice, swap_digits


def _hashes(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture(scope="module")
def tiny(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("eval-a")
    generate(out, n=14, seed=3, claims=2)
    return out


def _key(root: Path, dataset: str, name: str = "answer_key.jsonl") -> list[dict]:
    return [json.loads(line) for line in (root / dataset / name).read_text().splitlines()]


def test_same_seed_gives_identical_files(tiny: Path, tmp_path: Path) -> None:
    generate(tmp_path, n=14, seed=3, claims=2)
    first, second = _hashes(tiny), _hashes(tmp_path)
    locked = next(r["file"] for r in _key(tiny, "invoices-synthetic") if r["kind"] == "locked")
    first.pop(locked), second.pop(locked)  # PDF encryption salts are random by design
    assert first == second


def test_answer_key_points_at_real_files(tiny: Path) -> None:
    rows = _key(tiny, "invoices-synthetic")
    assert [r["kind"] for r in rows].count("invoice") == 14
    assert {r["kind"] for r in rows} == {"invoice", "letter", "locked"}
    assert all((tiny / r["file"]).exists() and r["synthetic"] for r in rows)
    assert {r["rendition"] for r in rows if r["kind"] == "invoice"} == {"clean", "scan", "photo"}
    assert (tiny / "invoices-synthetic" / "README.txt").read_text().startswith("SYNTHETIC")
    for packet in _key(tiny, "claims-synthetic"):
        assert all((tiny / d["file"]).exists() for d in packet["documents"])
    for q in _key(tiny, "questions-synthetic", "questions.jsonl"):
        assert (tiny / q["gold_file"]).exists() and q["gold_page"] >= 1


def test_clean_pdf_prints_the_answer_key_values(tiny: Path) -> None:
    """The answer key must describe the page: invoice number, vendor and total appear in the text layer."""
    clean = [r for r in _key(tiny, "invoices-synthetic") if r["kind"] == "invoice" and r["rendition"] == "clean"]
    assert clean
    for r in clean:
        text = " ".join((pypdf.PdfReader(tiny / r["file"]).pages[0].extract_text() or "").split())
        f = r["fields"]
        assert f["vendor_name"] in text
        assert f"{f['total']:.2f}" in text.replace(",", "")
        if f["invoice_number"]:
            assert f["invoice_number"] in text


def test_clean_claim_packets_break_no_case_rule() -> None:
    """Only planted packets may fail a case rule: the generator itself must not create accidental mismatches."""
    from eval.claims import make_packet

    for i in range(40):
        packet = make_packet(random.Random(f"clean-{i}"), "c", date(2026, 12, 1), None)
        docs = {d.doc_type: d.fields for d in packet.docs}
        invoices = [d.fields for d in packet.docs if d.doc_type == "invoice"]
        claim, policy = docs["claim_form"], docs["policy"]
        assert claim["policy_number"] == policy["policy_number"]
        assert claim["claimant_name"] == policy["policyholder_name"] == docs["medical_report"]["patient_name"]
        assert policy["period_start"] <= claim["incident_date"] <= policy["period_end"]
        assert claim["claimed_amount"] == round(sum(f["total"] for f in invoices), 2)
        assert claim["claimed_amount"] <= policy["coverage_limit"]


def test_locked_pdf_needs_a_password(tiny: Path) -> None:
    row = next(r for r in _key(tiny, "invoices-synthetic") if r["kind"] == "locked")
    reader = pypdf.PdfReader(tiny / row["file"])
    assert reader.is_encrypted and row["expected"]["error_code"] == "password_protected"


@pytest.mark.parametrize("kind", ERROR_KINDS)
def test_planted_errors_change_what_is_printed(kind: str) -> None:
    inv = make_invoice(random.Random(11), "t", "classic_left", date(2026, 12, 1), kind)
    f = inv.fields
    lines = round(sum(it["amount"] for it in f["line_items"]), 2)
    if kind == "swapped_total":
        assert round((f["subtotal"] or lines) + (f["tax"] or 0), 2) != f["total"]
    elif kind == "lines_mismatch":
        assert f["subtotal"] != lines
    elif kind == "missing_invoice_number":
        assert f["invoice_number"] is None
    elif kind == "future_issue_date":
        assert f["issue_date"] > "2026-12-01"
    else:
        assert f["due_date"] < f["issue_date"]


def test_swap_digits_keeps_length_and_changes_value() -> None:
    rng = random.Random(1)
    for value in (2592.0, 1234.56, 100.1):
        swapped = swap_digits(value, rng)
        assert swapped != value and sorted(f"{swapped:.2f}") == sorted(f"{value:.2f}")


@pytest.mark.parametrize("layout", LAYOUTS)
def test_every_layout_renders_one_page(layout: str) -> None:
    inv = make_invoice(random.Random(5), "t", layout, date(2026, 12, 1))
    inv.fields["line_items"] = (inv.fields["line_items"] * 8)[:8]  # the longest invoice still fits one page
    assert len(pypdf.PdfReader(io.BytesIO(render_invoice(inv))).pages) == 1

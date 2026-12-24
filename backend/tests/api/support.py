"""Shared fixtures and helpers for the BE tests (API, pipeline, worker). Each test folder's conftest re-exports them.

platform  a Platform with storage in a temp folder, a dispatcher that only records, and a webhook
          transport tests can swap for httpx.MockTransport
client    a TestClient on create_app(settings, platform); the worker does NOT run by itself,
          tests call run_jobs(platform) when they want the queue processed
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF

from app.core.config import get_settings
from app.services.platform import Platform
from app.storage import LocalDiskStorage
from app.worker.runner import sweep


class RecordingDispatcher:
    """Remembers which jobs were announced, so tests can assert "a job was queued" without a worker."""

    def __init__(self) -> None:
        self.notified: list[uuid.UUID] = []

    def notify(self, job_id: uuid.UUID) -> None:
        self.notified.append(job_id)


@pytest.fixture()
def platform(clean_db: str, tmp_path: Path) -> Platform:
    settings = get_settings().model_copy(
        update={"storage_dir": tmp_path / "files", "worker_mode": "off", "static_dir": tmp_path / "static"}
    )
    storage = LocalDiskStorage(tmp_path / "files", settings.signing_secret, settings.public_url)
    return Platform(settings=settings, storage=storage, dispatcher=RecordingDispatcher())


@pytest.fixture()
def client(platform: Platform) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(platform.settings, platform)) as c:
        yield c


def as_user(email: str, org_id: str | None = None) -> dict[str, str]:
    h = {"X-Dev-User": email}
    if org_id:
        h["X-Org-Id"] = org_id
    return h


def create_org(client: TestClient, email: str, template: str = "invoice", name: str = "Harbor & Pine") -> str:
    r = client.post("/v1/orgs", json={"name": name, "template": template}, headers=as_user(email))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def invoice_pdf(
    *,
    total: str = "2,592.00",
    number: str = "KOS-20431",
    vendor: str = "Kestrel Office Supply",
    issue_date: str = "2026-12-02",
    password: str | None = None,
) -> bytes:
    """A one-page SYNTHETIC text invoice. subtotal 2,400.00 + tax 192.00 = 2,592.00 unless `total` says otherwise."""
    pdf = FPDF()
    pdf.set_creation_date(datetime(2026, 12, 2, tzinfo=UTC))  # same inputs -> same bytes (sha256 tests)
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)

    def line(text: str) -> None:
        pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")

    for text in (
        vendor,
        "14 Larchmont Way, Example City",
        "Tax ID: EX-55-0192",
        "",
        "INVOICE",
        f"Invoice Number: {number}",
        f"Invoice Date: {issue_date}",
        "Due Date: 2027-01-01",
        "Bill To: Harbor & Pine Distribution",
        "",
    ):
        line(text)
    for cells in (
        ("Description", "Qty", "Unit Price", "Amount"),
        ("A4 paper box", "10", "120.00", "1,200.00"),
        ("Toner cartridge", "4", "300.00", "1,200.00"),
    ):
        for width, cell in zip((90, 25, 35, 30), cells, strict=True):
            pdf.cell(width, 7, cell)
        pdf.ln(7)
    for text in (
        "",
        "Subtotal: 2,400.00",
        "Tax (8%): 192.00",
        f"Total: {total}",
        "Currency: USD",
        "Payment Terms: Net 30",
    ):
        line(text)
    if password:
        pdf.set_encryption(owner_password=password + "-owner", user_password=password)
    return bytes(pdf.output())


def upload(
    client: TestClient, headers: dict[str, str], data: bytes, *, name: str = "KOS-20431.pdf", key: str | None = None
) -> Any:
    h = dict(headers)
    if key:
        h["Idempotency-Key"] = key
    return client.post("/v1/documents", files={"file": (name, data, "application/pdf")}, headers=h)


def run_jobs(platform: Platform, limit: int = 50) -> int:
    """Process every due job now (what the worker would do)."""
    return sweep(limit=limit, platform=platform)

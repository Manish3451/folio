"""Shared, cached inputs for the document-AI tests: generated files, read once per test session.

The real RapidOCR engine runs here (free, local). Paid models never do: tests that need an LLM or
a vision model pass small fakes that implement the port.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from app.docai.reader import read_document
from app.domain.parsed import ParsedDoc
from app.ports import LLMResponse
from app.providers.ocr_rapid import RapidOCRAdapter
from tests.docai import samples


@pytest.fixture(scope="session")
def ocr() -> RapidOCRAdapter:
    return RapidOCRAdapter()


@pytest.fixture(scope="session")
def scan_img():
    return samples.scan_image(samples.invoice_pdf("classic"))


@pytest.fixture(scope="session")
def text_docs() -> dict[str, ParsedDoc]:
    files = {
        "classic": samples.invoice_pdf("classic"),
        "right": samples.invoice_pdf("right"),
        "boxed": samples.invoice_pdf("boxed"),
        "claim": samples.claim_form_pdf(),
        "policy": samples.policy_pdf(),
        "medical": samples.medical_report_pdf(),
        "letter": samples.vendor_letter_pdf(),
    }
    return {name: read_document(data, f"{name}.pdf", ocr=None) for name, data in files.items()}


@pytest.fixture(scope="session")
def scan_doc(ocr, scan_img) -> ParsedDoc:
    return read_document(samples.png_bytes(scan_img), "scan.png", ocr=ocr)


@dataclass
class FakeLLM:
    """An LLMPort that replies with canned JSON and remembers what it was asked."""

    reply: str
    cost: float = 0.001
    name: str = "fake-llm"
    prompts: list[str] = field(default_factory=list)

    def complete_json(self, system: str, user: str, *, schema: dict | None = None) -> LLMResponse:
        self.prompts.append(user)
        return LLMResponse(text=self.reply, cost_usd=self.cost, model=self.name)

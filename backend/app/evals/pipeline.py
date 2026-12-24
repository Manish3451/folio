"""Run ONE file through Folio's document steps in-process, the same calls the worker makes, and time it.

    file bytes ──read_document──▶ ParsedDoc ──classify──▶ Classification
                                                │ known type?
                                                ├─ yes ─▶ extract ──▶ run_checks ──▶ decide
                                                └─ no ──▶ decide([])  → needs_review "unknown type"

Why in-process and not through the API: the eval should measure the document AI and the checks, not the
database, the queue or the network. No rows are written. The wall clock covers read → decide.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.core.config import Settings
from app.domain.checks import CheckResult, Decision, RuleConfig, VerifyContext
from app.domain.extraction import Classification, ExtractionResult, Pipeline
from app.domain.parsed import ParsedDoc
from app.domain.schema import UNKNOWN_TYPE, DocSchema
from app.ports import CostMeter, LLMPort, OCRPort, VLMPort

# Eval pipeline letter -> app.docai.extract pipeline name. A is the free path.
EXTRACT_PIPELINE: dict[str, Pipeline] = {"A": "rules", "B": "rules+llm", "C": "vlm+llm", "D": "router"}
PIPELINE_TITLES = {
    "A": "OCR only (RapidOCR + label rules), free",
    "B": "OCR + LLM fills missing fields, PAID",
    "C": "VLM + LLM, PAID",
    "D": "OCR + VLM on poor pages + checks (router), PAID",
    "E-keyword": "Ask: keyword search (Postgres full text, BM25-like), free",
    "E-hybrid": "Ask: keyword + local embeddings (fastembed), free",
    "E-hybrid-rerank": "Ask: hybrid + local reranker",
}


class PaidPipelineDisabled(Exception):
    """Pipelines B-D call paid models. They refuse to start unless paid calls are switched on."""


@dataclass
class Tools:
    """The adapters one eval run uses. On pipeline A only `ocr` is set and nothing can spend money."""

    ocr: OCRPort | None
    meter: CostMeter
    extract_pipeline: Pipeline = "rules"
    llm: LLMPort | None = None
    vlm: VLMPort | None = None


@dataclass
class Processed:
    filename: str
    seconds: float
    doc: ParsedDoc | None = None
    classification: Classification | None = None
    schema: DocSchema | None = None
    extraction: ExtractionResult | None = None
    checks: list[CheckResult] = field(default_factory=list)
    decision: Decision | None = None
    ctx: VerifyContext | None = None
    rules: list[RuleConfig] = field(default_factory=list)
    error_code: str | None = None  # DocumentReadError.code when the file could not be read
    error: str = ""

    @property
    def status(self) -> str:
        if self.error_code or self.decision is None:
            return "failed"
        return self.decision.status

    @property
    def doc_type(self) -> str:
        return self.classification.doc_type if self.classification else UNKNOWN_TYPE

    @property
    def data(self) -> dict[str, Any] | None:
        return self.extraction.data if self.extraction else None

    @property
    def strategies(self) -> list[str]:
        return [p.strategy for p in self.doc.pages] if self.doc else []


def make_tools(pipeline: str, settings: Settings) -> Tools:
    """Adapters for pipeline A (free) or B-D (paid, refused unless switched on in settings)."""
    if pipeline not in EXTRACT_PIPELINE:
        raise ValueError(f"pipeline {pipeline!r} is not an extraction pipeline (A, B, C or D)")
    if pipeline != "A" and (not settings.paid_llm_on or (pipeline in ("C", "D") and not settings.paid_vlm_on)):
        raise PaidPipelineDisabled(
            f"Pipeline {pipeline} calls paid models. It is off: set LLM_PROVIDER, LLM_API_KEY and "
            "LLM_MAX_COST_USD > 0 (and VLM_PROVIDER for C and D), and only with the owner's OK."
        )
    from app.providers.factory import make_llm, make_ocr, make_vlm

    if pipeline == "A":
        return Tools(ocr=make_ocr(settings), meter=CostMeter(0.0))
    meter = CostMeter(settings.llm_max_cost_usd)
    org = {"llm_enabled": True, "vlm_enabled": pipeline in ("C", "D")}
    return Tools(
        ocr=make_ocr(settings),
        meter=meter,
        extract_pipeline=EXTRACT_PIPELINE[pipeline],
        llm=make_llm(settings, org, meter),
        vlm=make_vlm(settings, org, meter) if pipeline in ("C", "D") else None,
    )


def process(data: bytes, filename: str, schemas: list[DocSchema], tools: Tools, today: date) -> Processed:
    """read → classify → extract → verify → decide for one file, timed with a wall clock."""
    from app.docai.classify import classify
    from app.docai.extract import extract
    from app.docai.reader import DocumentReadError, read_document
    from app.verify.catalog import default_rules
    from app.verify.engine import decide, run_checks

    start = time.perf_counter()
    out = Processed(filename=filename, seconds=0.0)
    try:
        out.doc = read_document(data, filename, ocr=tools.ocr, vlm=tools.vlm, meter=tools.meter)
    except DocumentReadError as e:
        out.error_code, out.error = e.code, str(e)
        out.seconds = time.perf_counter() - start
        return out
    out.classification = classify(out.doc, schemas, llm=tools.llm, meter=tools.meter)
    out.schema = next((s for s in schemas if s.doc_type == out.classification.doc_type), None)
    if out.schema is not None:
        out.extraction = extract(out.doc, out.schema, pipeline=tools.extract_pipeline, llm=tools.llm, meter=tools.meter)
        out.ctx = VerifyContext(today=today, low_quality_pages={p.number for p in out.doc.pages if p.low_quality})
        out.rules = default_rules(out.schema.doc_type)
        out.checks = run_checks(out.doc, out.extraction, out.schema, out.rules, out.ctx)
    out.decision = decide(out.checks, out.classification)
    out.seconds = time.perf_counter() - start
    return out


def check_fires(p: Processed, rule_name: str) -> bool:
    """Would this rule fail on this document if it were blocking? (A non-blocking rule's failure shows as
    "warn", and so does "could not check", so we re-run that one rule as blocking to tell them apart.)"""
    from app.verify.engine import run_checks

    rule = next((r for r in p.rules if r.name == rule_name), None)
    if rule is None or p.doc is None or p.extraction is None or p.schema is None or p.ctx is None:
        return False
    strict = rule.model_copy(update={"blocking": True})
    return any(c.status == "fail" for c in run_checks(p.doc, p.extraction, p.schema, [strict], p.ctx))

"""run_eval(): score one pipeline on one SYNTHETIC dataset and write the report text.

    dataset              pipelines              what it measures
    invoices-synthetic   A (free), B/C/D (paid) fields, tables, JSON validity, planted errors, latency, cost
    claims-synthetic     A (free), B/C/D (paid) claim documents + cross-document case checks
    questions-synthetic  E-keyword, E-hybrid,   Recall@K, citation accuracy
                         E-hybrid-rerank

Used by the CLI (eval/run.py) and by the API's "Run evaluation" button (BE's job calls run_eval).
Paid pipelines raise PaidPipelineDisabled unless settings.paid_llm_on: no paid call can sneak in.
"""

from __future__ import annotations

import io
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.config import Settings, get_settings
from app.evals import claim_eval, invoice_eval, question_eval
from app.evals.dataset import DATA_DIR, answer_key, ensure_datasets, manifest
from app.evals.pipeline import PIPELINE_TITLES, PaidPipelineDisabled, Tools, make_tools
from app.evals.report import Section, render
from app.schemas.api import EvalMetrics

__all__ = ["EvalOutcome", "PaidPipelineDisabled", "run_eval", "save_run"]

Progress = Callable[[str], None]


@dataclass
class EvalOutcome:
    metrics: EvalMetrics
    per_field: dict[str, float]
    documents: int
    report_md: str


def _warm_up(tools: Tools) -> None:
    """Load the OCR models once before the clock starts: a running worker has them loaded already."""
    if tools.ocr is None:
        return
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (400, 80), "white")
    ImageDraw.Draw(img).text((10, 30), "warm up 123", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    tools.ocr.read_image(buf.getvalue())


def _schemas(template_set: str) -> list:
    from app.docai.templates import TEMPLATE_SETS, TEMPLATES

    return [TEMPLATES[name] for name in TEMPLATE_SETS[template_set]]


def _command(dataset: str, pipeline: str, limit: int | None) -> str:
    extra = f" --limit {limit}" if limit else ""
    return f"cd backend && uv run python -m eval.run --dataset {dataset} --pipeline {pipeline}{extra}"


def _ocr_note(tools: Tools) -> str:
    return f"OCR: {tools.ocr.name}, local CPU" if tools.ocr else "OCR: off"


def run_eval(
    dataset: str,
    pipeline: str,
    limit: int | None = None,
    *,
    data_dir: Path = DATA_DIR,
    settings: Settings | None = None,
    progress: Progress | None = None,
) -> EvalOutcome:
    """Score `pipeline` on `dataset` (the first `limit` items when given). See the module docstring."""
    settings = settings or get_settings()
    say = progress or (lambda _msg: None)
    if data_dir == DATA_DIR:
        ensure_datasets(data_dir)
    info = manifest(dataset, data_dir)
    today = date.fromisoformat(info.get("as_of", date.today().isoformat()))
    command = _command(dataset, pipeline, limit)
    title = PIPELINE_TITLES.get(pipeline, pipeline)

    if dataset == "questions-synthetic":
        if pipeline not in question_eval.MODES:
            raise ValueError("questions-synthetic is scored with E-keyword, E-hybrid or E-hybrid-rerank")
        questions = answer_key(dataset, data_dir)[:limit]
        tools = make_tools("A", settings)
        embedder, reranker, note = question_eval.make_search_tools(pipeline, settings)
        files = question_eval.corpus_files(
            data_dir, answer_key("invoices-synthetic", data_dir), answer_key("claims-synthetic", data_dir)
        )
        corpus = question_eval.read_corpus(
            data_dir, files, _schemas("insurance_claim"), tools, today, lambda i, n, f: say(f"read {i}/{n} {f}")
        )
        say(f"indexing {len(corpus)} documents and asking {len(questions)} questions")
        results = question_eval.score_questions(questions, corpus, pipeline, settings, embedder, reranker)
        metrics, per_field, sections = question_eval.aggregate(results, note)
        description = [
            f"Dataset: {len(questions)} SYNTHETIC questions with a gold document + page, over a corpus of "
            f"{len(corpus)} SYNTHETIC files (invoices incl. scans and photos, letters, claim packets).",
            _ocr_note(tools) + " (corpus reads cached by file hash + app/docai code hash).",
        ]
        return EvalOutcome(
            metrics,
            per_field,
            len(questions),
            render(dataset, pipeline, title, command, description, metrics, sections),
        )

    if dataset not in ("invoices-synthetic", "claims-synthetic"):
        raise ValueError(f"unknown dataset {dataset!r}")
    tools = make_tools(pipeline, settings)
    _warm_up(tools)
    rows = answer_key(dataset, data_dir)[:limit]
    root = data_dir
    sections: list[Section]
    if dataset == "invoices-synthetic":
        schemas = _schemas("invoice")
        results = invoice_eval.score_rows(
            rows,
            root,
            schemas,
            schemas[0],
            tools,
            today,
            lambda i, n, r: say(f"{i}/{n} {r.row['file']} -> {r.processed.status} ({r.processed.seconds:.1f} s)"),
        )
        metrics, per_field, sections = invoice_eval.aggregate(results, tools.meter.spent_usd)
        n_inv = sum(r["kind"] == "invoice" for r in rows)
        documents = len(rows)
        description = [
            f"Dataset: {documents} SYNTHETIC files = {n_inv} invoices ({info['seed']=} seed), "
            f"{sum(r['kind'] == 'letter' for r in rows)} vendor letters, {sum(r['kind'] == 'locked' for r in rows)} "
            f"password-protected PDF. Layouts: {', '.join(info['layouts'])}. Renditions: clean text PDF, office scan "
            "(image-only PDF or PNG, tilt 0.5-3 degrees, dust, JPEG artefacts), phone photo (perspective, tilt, uneven "
            f"light, blur, JPEG). {sum(1 for r in rows if r['planted_error'])} invoices carry one planted error.",
            f"Eval 'today' (for future-date checks): {today.isoformat()}.",
            _ocr_note(tools) + ". Latency = wall clock read -> decide per file, models loaded once before timing.",
            f"Cost: ${tools.meter.spent_usd:.4f} in total (CostMeter).",
        ]
    else:
        schemas = _schemas("insurance_claim")
        results_c = claim_eval.score_packets(
            rows, root, schemas, tools, today, lambda i, n, r: say(f"packet {i}/{n} {r.row['id']}: {r.failed_rules}")
        )
        metrics, per_field, sections = claim_eval.aggregate(results_c, tools.meter.spent_usd)
        documents = sum(len(r["documents"]) for r in rows)
        description = [
            f"Dataset: {len(rows)} SYNTHETIC claim packets, {documents} documents (claim form, 2-page policy, "
            f"1-2 repair/clinic invoices, medical report; every 4th packet has a scanned invoice). "
            f"{sum(1 for r in rows if r['planted_error'])} packets carry one planted cross-document mismatch.",
            _ocr_note(tools) + ". Classified among claim_form, policy, medical_report, invoice.",
            f"Cost: ${tools.meter.spent_usd:.4f} in total (CostMeter).",
        ]
    report = render(dataset, pipeline, title, command, description, metrics, sections)
    return EvalOutcome(metrics, per_field, documents, report)


def save_run(outcome: EvalOutcome, dataset: str, pipeline: str, settings: Settings | None = None) -> uuid.UUID:
    """Store the run as a shared EvalRun row (org_id NULL, synthetic) so the Evaluations page lists it."""
    from app.db.models import EvalRun
    from app.db.session import system_session

    url = (settings or get_settings()).database_url
    run_id = uuid.uuid4()
    with system_session(url) as s:
        s.add(
            EvalRun(
                id=run_id,
                org_id=None,
                dataset=dataset,
                pipeline=pipeline,
                status="done",
                synthetic=True,
                documents=outcome.documents,
                metrics=outcome.metrics.model_dump(),
                per_field=outcome.per_field,
                finished_at=datetime.now(UTC),
            )
        )
    return run_id

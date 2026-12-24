"""The six pipeline stages. Each one: does its work, saves its output, and leaves an Event that says so.

    read ─▶ classify ─▶ extract ─▶ verify ─▶ index ─▶ finalize
    reading  classifying  extracting  verifying (index runs inside "verifying")  done | needs_review

Every stage has the same three methods:
    is_done(session, run)  is my output already saved for this run?  (then the runner skips me)
    restore(session, run)  load my saved output into the run, so later stages can use it
    run(session, run)      do the work, save it, return a sentence for the timeline

The runner (app/pipeline/runner.py) writes the stage's Event in the SAME transaction as its output, so
"output saved" and "stage done" can never disagree after a crash.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models import Document, Extraction, ReviewItem
from app.db.session import org_session
from app.docai.classify import classify
from app.docai.extract import extract
from app.docai.reader import DocumentReadError, read_document, render_page_png
from app.domain.checks import Decision
from app.domain.extraction import Classification
from app.domain.parsed import Page
from app.domain.schema import UNKNOWN_TYPE
from app.pipeline.context import PermanentFailure, RunState, StageOutcome
from app.providers.embeddings import make_embedder
from app.providers.factory import make_llm, make_ocr, make_vlm
from app.rag.chunking import chunk_document
from app.rag.indexing import index_document
from app.repositories import mappers
from app.repositories.config import SchemaRepository
from app.repositories.documents import DocumentRepository
from app.repositories.operations import UsageRepository
from app.repositories.review import ReviewRepository
from app.services import cases, events, webhooks
from app.services.verification import READ_EVENT, SavedInputs, check_saved, load_parsed, save_checks, schema_for
from app.storage import page_image_path
from app.verify.engine import decide

log = logging.getLogger(__name__)

READER_LABEL = {"text": "plain text", "ocr": "OCR", "vlm": "vision model"}


def _doc(session: Session, run: RunState) -> Document:
    doc = DocumentRepository(session, run.org_id).get(run.document_id)
    if doc is None:
        raise PermanentFailure("the document was deleted while it was being processed")
    return doc


def page_message(page: Page) -> str:
    """e.g. "Page 3 OCR: mean confidence 0.41, vision model is off, page marked low quality"."""
    parts = [f"Page {page.number} {READER_LABEL.get(page.strategy, page.strategy)}"]
    details = []
    if page.strategy != "text":
        details.append(f"mean confidence {page.mean_confidence:.2f}")
    if page.strategy_reason:
        details.append(page.strategy_reason.rstrip("."))
    if page.low_quality:
        details.append("page marked low quality")
    return parts[0] + (": " + ", ".join(details) if details else "")


class Stage:
    name: str = ""  # the Event kind this stage leaves when finished
    status: str | None = None  # the document status while it runs (None = keep)

    def is_done(self, session: Session, run: RunState) -> bool:
        return DocumentRepository(session, run.org_id).stage_event(run.document_id, self.name, run.run) is not None

    def restore(self, session: Session, run: RunState) -> None:
        return None

    def run(self, session: Session, run: RunState) -> StageOutcome:
        raise NotImplementedError


class ReadStage(Stage):
    """Read every page (text layer / OCR / vision), save pages + lines + a PNG of each page for the viewer."""

    name, status = READ_EVENT, "reading"

    def is_done(self, session: Session, run: RunState) -> bool:
        repo = DocumentRepository(session, run.org_id)
        if run.reread:
            return repo.stage_event(run.document_id, self.name, run.run) is not None
        # Pages from an earlier run are reused: reading again would cost time (and money on paid readers).
        return bool(repo.pages(run.document_id)) and repo.latest_event(run.document_id, self.name) is not None

    def restore(self, session: Session, run: RunState) -> None:
        repo = DocumentRepository(session, run.org_id)
        run.parsed = load_parsed(repo, _doc(session, run))

    def _on_page(self, run: RunState) -> Callable[[Page, float], None]:
        def on_page(page: Page, seconds: float) -> None:
            # Own short transaction, so the pipeline board shows progress while later pages are still read.
            with org_session(run.org_id) as s:
                events.record(
                    s,
                    run.org_id,
                    "page.read",
                    page_message(page),
                    document_id=run.document_id,
                    duration_ms=int(seconds * 1000),
                    data={"run": run.run, "page": page.number, "strategy": page.strategy},
                )

        return on_page

    def run(self, session: Session, run: RunState) -> StageOutcome:
        repo = DocumentRepository(session, run.org_id)
        doc = _doc(session, run)
        storage, settings = run.platform.storage, run.platform.settings
        data = storage.get(doc.storage_path)
        try:
            parsed = read_document(
                data,
                doc.filename,
                ocr=make_ocr(settings),
                vlm=make_vlm(settings, run.org_settings, run.meter),
                meter=run.meter,
                on_page=self._on_page(run),
            )
        except DocumentReadError as e:
            raise PermanentFailure(str(e)) from e
        repo.delete_read_output(doc.id)
        session.flush()
        for page in parsed.pages:
            row, lines = mappers.page_rows(doc.id, run.org_id, page, 0.0)
            try:
                png = render_page_png(data, doc.mime, page.number)
                row.image_path = page_image_path(run.org_id, doc.id, page.number)
                storage.put(row.image_path, png, "image/png")
            except (DocumentReadError, OSError, ValueError) as e:
                log.warning("page %s of %s not rendered: %s", page.number, doc.id, e)
            session.add(row)
            session.flush()
            session.add_all(lines)
        session.flush()
        page_seconds = {
            e.data.get("page"): (e.duration_ms or 0) / 1000
            for e in repo.events(doc.id)
            if e.kind == "page.read" and (e.data or {}).get("run") == run.run
        }
        for row in repo.pages(doc.id):
            row.seconds = page_seconds.get(row.number, 0.0)
        doc.page_count = len(parsed.pages)
        UsageRepository(session, run.org_id).add(datetime.now(UTC).date(), pages=len(parsed.pages))
        run.parsed = parsed
        counts = Counter(p.strategy for p in parsed.pages)
        how = ", ".join(f"{n} {READER_LABEL[s]}" for s, n in counts.items())
        low = sum(1 for p in parsed.pages if p.low_quality)
        message = f"{len(parsed.pages)} page{'s' if len(parsed.pages) != 1 else ''} read: {how}"
        if low:
            message += f"; {low} low quality"
        return StageOutcome(message, {"meta": mappers.read_meta(parsed), "pages": len(parsed.pages), "readers": counts})


class ClassifyStage(Stage):
    """Which of the org's document types is this? "unknown" is an honest answer, never a forced guess."""

    name, status = "classified", "classifying"

    def restore(self, session: Session, run: RunState) -> None:
        event = DocumentRepository(session, run.org_id).stage_event(run.document_id, self.name, run.run)
        assert event is not None
        run.classification = Classification.model_validate(event.data["classification"])

    def run(self, session: Session, run: RunState) -> StageOutcome:
        assert run.parsed is not None
        schemas = [mappers.doc_schema(r) for r in SchemaRepository(session, run.org_id).active()]
        llm = make_llm(run.platform.settings, run.org_settings, run.meter) if run.uses_llm else None
        c = classify(run.parsed, schemas, llm=llm, meter=run.meter)
        doc = _doc(session, run)
        doc.doc_type = c.doc_type
        doc.type_confidence = c.confidence
        run.classification = c
        if c.doc_type == UNKNOWN_TYPE:
            message = "unknown type" + (f": {c.reason}" if c.reason else "")
        else:
            message = c.reason or f"{c.doc_type}, {c.method} score {c.confidence:.2f}"
        return StageOutcome(message, {"classification": c.model_dump(mode="json")})


class ExtractStage(Stage):
    """Fill the schema of that type; every kept value has page + box + quote (DA's extract())."""

    name, status = "extracted", "extracting"

    def restore(self, session: Session, run: RunState) -> None:
        repo = DocumentRepository(session, run.org_id)
        event = repo.stage_event(run.document_id, self.name, run.run)
        assert event is not None
        ext_id = event.data.get("extraction_id")
        if not ext_id:
            return
        ext = session.get(Extraction, ext_id)
        if ext is None:
            return
        run.extraction_id = ext.id
        run.extraction = mappers.extraction_result(ext, repo.fields(ext.id))
        run.schema = schema_for(session, run.org_id, ext)

    def run(self, session: Session, run: RunState) -> StageOutcome:
        assert run.parsed is not None and run.classification is not None
        c = run.classification
        row = SchemaRepository(session, run.org_id).active_for(c.doc_type) if c.doc_type != UNKNOWN_TYPE else None
        if row is None:
            return StageOutcome("nothing extracted: the document type is unknown", {"extraction_id": None})
        schema = mappers.doc_schema(row)
        llm = make_llm(run.platform.settings, run.org_settings, run.meter) if run.uses_llm else None
        started = time.perf_counter()
        result = extract(run.parsed, schema, pipeline=run.pipeline, llm=llm, meter=run.meter)  # type: ignore[arg-type]
        seconds = time.perf_counter() - started
        repo = DocumentRepository(session, run.org_id)
        repo.retire_extractions(run.document_id)
        ext = Extraction(
            document_id=run.document_id,
            org_id=run.org_id,
            schema_id=row.id,
            doc_type=schema.doc_type,
            schema_version=row.version,
            pipeline=result.pipeline,
            classification=c.model_dump(mode="json"),
            data=result.data,
            dropped={"items": [d.model_dump(mode="json") for d in result.dropped]},
            valid=result.valid,
            validation_errors=list(result.validation_errors),
            warnings=list(result.warnings),
            cost_usd=result.cost_usd,
            seconds=round(seconds, 3),
            is_current=True,
        )
        session.add(ext)
        session.flush()
        session.add_all([mappers.field_row(ext.id, run.org_id, f) for f in result.fields])
        session.flush()
        run.extraction_id, run.extraction, run.schema = ext.id, result, schema
        filled = sum(1 for f in schema.fields if result.data.get(f.name) not in (None, "", []))
        by_model = sum(1 for f in result.fields if f.source in ("llm", "vlm"))
        message = f"label rules filled {filled - min(filled, by_model)} of {len(schema.fields)} fields"
        if llm is None:
            empty = len(schema.fields) - filled
            message += f"; {empty} left empty, model is off" if empty else ", model is off"
        else:
            message += f"; model filled {by_model}"
        if result.dropped:
            message += (
                f"; {len(result.dropped)} value{'s' if len(result.dropped) != 1 else ''} dropped (quote not on page)"
            )
        return StageOutcome(message, {"extraction_id": str(ext.id), "filled": filled, "fields": len(schema.fields)})


class VerifyStage(Stage):
    """Independent checks in plain code (RV's run_checks): schema, required, arithmetic, evidence, rules."""

    name, status = "verified", "verifying"

    def restore(self, session: Session, run: RunState) -> None:
        if run.extraction_id:
            repo = DocumentRepository(session, run.org_id)
            run.checks = [mappers.check_result(c) for c in repo.checks(run.extraction_id)]

    def run(self, session: Session, run: RunState) -> StageOutcome:
        if run.extraction_id is None or run.extraction is None or run.schema is None or run.parsed is None:
            run.checks = []
            return StageOutcome("no checks: nothing was extracted")
        ext = session.get(Extraction, run.extraction_id)
        assert ext is not None
        inputs = SavedInputs(parsed=run.parsed, extraction=ext, result=run.extraction, schema=run.schema)
        run.checks = check_saved(session, run.org_id, _doc(session, run), inputs)
        save_checks(session, run.org_id, run.extraction_id, run.checks)
        failed = [c for c in run.checks if c.status == "fail"]
        passed = sum(1 for c in run.checks if c.status == "pass")
        message = f"{len(run.checks)} checks: {passed} passed"
        if failed:
            message += f", {len(failed)} failed ({', '.join(c.name for c in failed)})"
        return StageOutcome(message, {"passed": passed, "failed": [c.name for c in failed]})


class IndexStage(Stage):
    """Cut pages into chunks and index them for search / ask. A search problem never fails the document."""

    name, status = "indexed", None

    def run(self, session: Session, run: RunState) -> StageOutcome:
        assert run.parsed is not None
        chunks = chunk_document(run.parsed, run.extraction)
        try:
            embedder = make_embedder(run.platform.settings, run.org_settings)
            with session.begin_nested():
                count = index_document(session, run.org_id, run.document_id, chunks, embedder)
        except Exception as e:  # search is secondary: keep the result, say what went wrong
            log.warning("indexing %s failed: %s", run.document_id, e)
            return StageOutcome(f"search index not updated: {type(e).__name__}: {e}"[:500], {"error": True})
        vectors = "with embeddings" if embedder is not None else "keyword only"
        return StageOutcome(f"{count} search chunks indexed ({vectors})", {"chunks": count})


class FinalizeStage(Stage):
    """Decide done or needs_review, open the review item, count usage, queue webhooks, re-check the case."""

    name, status = "finished", None

    def run(self, session: Session, run: RunState) -> StageOutcome:
        assert run.classification is not None
        decision: Decision = decide(run.checks, run.classification)
        doc = _doc(session, run)
        repo = DocumentRepository(session, run.org_id)
        first_finish = repo.latest_event(doc.id, self.name) is None
        doc.status = decision.status
        doc.review_reasons = list(decision.reasons)
        doc.error = None
        doc.done_at = datetime.now(UTC)
        if decision.status == "needs_review":
            reviews = ReviewRepository(session, run.org_id)
            item = reviews.open_for_document(doc.id)
            if item is None:
                session.add(
                    ReviewItem(
                        org_id=run.org_id,
                        document_id=doc.id,
                        case_id=doc.case_id,
                        extraction_id=run.extraction_id,
                        reasons=list(decision.reasons),
                        status="open",
                    )
                )
            else:
                item.reasons = list(decision.reasons)
                item.extraction_id = run.extraction_id
        UsageRepository(session, run.org_id).add(doc.done_at.date(), documents=1 if first_finish else 0)
        session.flush()
        run.jobs_to_notify += webhooks.enqueue(
            session, run.org_id, f"document.{decision.status}", webhooks.document_payload(doc)
        )
        if doc.case_id:
            run.jobs_to_notify += cases.recheck(session, run.org_id, doc.case_id)
        blocking = [c for c in run.checks if c.blocking]
        if decision.status == "done":
            message = f"done: all {len(blocking)} blocking checks passed"
        else:
            message = "needs review: " + ", ".join(decision.reasons)
        return StageOutcome(message, {"status": decision.status, "reasons": list(decision.reasons)})


STAGES: tuple[Stage, ...] = (
    ReadStage(),
    ClassifyStage(),
    ExtractStage(),
    VerifyStage(),
    IndexStage(),
    FinalizeStage(),
)

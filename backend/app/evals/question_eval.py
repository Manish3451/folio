"""Score search and ask on questions-synthetic: Recall@1/5/10 and citation accuracy.

    corpus (every invoice + claim file) ──process()──▶ ParsedDoc + extraction ──chunk_document()──▶ chunks
          │
          ▼  a TEMPORARY org in the Postgres from settings (removed at the end, even on errors)
    index_document() ──▶ chunks table ──search(question)──▶ top 10 hits ──▶ is the gold page among them?
                                     └─answer(question)──▶ citations ──▶ do they point at the gold page?

Why the real database: keyword search IS Postgres full text (ts_rank_cd), so an in-memory copy would
score a different search engine. Reading the corpus is cached on disk (by file hash and a hash of the
app/docai code), because retrieval latency is not what this dataset measures.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR, Settings
from app.domain.extraction import ExtractionResult
from app.domain.parsed import ParsedDoc
from app.domain.schema import DocSchema
from app.domain.search import SearchMode
from app.evals.metrics import hit_at_k, ratio
from app.evals.pipeline import Tools, process
from app.evals.report import Section, table
from app.schemas.api import EvalMetrics

MODES: dict[str, SearchMode] = {"E-keyword": "keyword", "E-hybrid": "hybrid", "E-hybrid-rerank": "hybrid_rerank"}
_MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg"}


class PipelineUnavailable(Exception):
    """A free search pipeline whose local model could not be loaded on this machine."""


@dataclass
class CorpusDoc:
    rel: str  # path under data/eval, the questions' gold_file
    document_id: uuid.UUID
    doc: ParsedDoc
    extraction: ExtractionResult | None
    doc_type: str
    data: bytes = b""


@dataclass
class QuestionResult:
    row: dict[str, Any]
    ranked: list[tuple[str, int, int]]
    citations: list[tuple[str, int, bool]] = field(default_factory=list)  # (file, page, verified)
    answered: bool = False

    def hit(self, k: int) -> bool:
        return hit_at_k(self.ranked, self.row["gold_file"], self.row["gold_page"], k)

    def citation_right(self, file: str, page: int, verified: bool) -> bool:
        return verified and file == self.row["gold_file"] and page == self.row["gold_page"]


def _code_hash() -> str:
    """Changes whenever the reading/classify/extract code changes, so the cache never serves stale reads."""
    h = hashlib.sha256()
    for path in sorted((BACKEND_DIR / "app" / "docai").rglob("*.py")):
        h.update(path.read_bytes())
    return h.hexdigest()[:16]


def corpus_files(data_dir: Path, invoice_rows: list[dict[str, Any]], claim_rows: list[dict[str, Any]]) -> list[str]:
    files = [r["file"] for r in invoice_rows if r["kind"] != "locked"]
    return files + [d["file"] for r in claim_rows for d in r["documents"]]


def read_corpus(
    data_dir: Path,
    files: list[str],
    schemas: list[DocSchema],
    tools: Tools,
    today: date,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> list[CorpusDoc]:
    cache = data_dir / ".cache" / _code_hash()
    cache.mkdir(parents=True, exist_ok=True)
    out = []
    for i, rel in enumerate(files, start=1):
        data = (data_dir / rel).read_bytes()
        key = cache / f"{hashlib.sha256(data).hexdigest()[:24]}.json"
        if key.exists():
            saved = json.loads(key.read_text())
            doc = ParsedDoc.model_validate(saved["doc"])
            extraction = ExtractionResult.model_validate(saved["extraction"]) if saved["extraction"] else None
            doc_type = saved["doc_type"]
        else:
            p = process(data, Path(rel).name, schemas, tools, today)
            if p.doc is None:
                continue
            doc, extraction, doc_type = p.doc, p.extraction, p.doc_type
            key.write_text(
                json.dumps(
                    {
                        "doc": doc.model_dump(mode="json"),
                        "extraction": extraction.model_dump(mode="json") if extraction else None,
                        "doc_type": doc_type,
                    }
                )
            )
        out.append(CorpusDoc(rel, uuid.uuid4(), doc, extraction, doc_type, data))
        if on_progress:
            on_progress(i, len(files), rel)
    return out


def make_search_tools(pipeline: str, settings: Settings) -> tuple[Any, Any, str]:
    """(embedder, reranker, note) for an E pipeline, LOCAL models only: nothing here can spend money."""
    from app.providers.embeddings import make_embedder
    from app.providers.rerank import CrossEncoderReranker, make_reranker

    if pipeline == "E-keyword":
        return None, None, "keyword only, no models"
    local = settings.model_copy(update={"embedding_provider": "local", "rerank_provider": "local"})
    try:
        embedder = make_embedder(local, {})
        assert embedder is not None
        embedder.embed(["warm up"])
    except Exception as e:
        raise PipelineUnavailable(f"local embedder {settings.embedding_model} could not load: {e}") from e
    note = f"local embeddings {settings.embedding_model} (fastembed, CPU, free)"
    if pipeline == "E-hybrid":
        return embedder, None, note
    reranker = make_reranker(local, {})
    kind = (
        "cross-encoder" if isinstance(reranker, CrossEncoderReranker) else "lexical fallback (cross-encoder not loaded)"
    )
    return embedder, reranker, f"{note}; reranker: {kind}"


def score_questions(
    questions: list[dict[str, Any]],
    corpus: list[CorpusDoc],
    pipeline: str,
    settings: Settings,
    embedder: Any,
    reranker: Any,
) -> list[QuestionResult]:
    """Index the corpus into a temporary org, ask every question, then delete the org."""
    from app.db.models import Document, LineRow, Org, PageRow
    from app.db.session import org_session, system_session
    from app.rag.ask import answer
    from app.rag.chunking import chunk_document
    from app.rag.indexing import index_document
    from app.rag.search import search

    url = settings.database_url
    org_id = uuid.uuid4()
    by_id = {c.document_id: c.rel for c in corpus}
    with system_session(url) as s:
        s.add(Org(id=org_id, name="Folio eval, temporary (SYNTHETIC)", settings={}))
    try:
        with org_session(org_id, url) as s:
            for c in corpus:
                s.add(
                    Document(
                        id=c.document_id,
                        org_id=org_id,
                        filename=Path(c.rel).name,
                        mime=_MIME[Path(c.rel).suffix],
                        bytes=len(c.data),
                        sha256=hashlib.sha256(c.data).hexdigest(),
                        storage_path=f"eval/{c.rel}",
                        status="done",
                        doc_type=c.doc_type,
                        page_count=len(c.doc.pages),
                    )
                )
            s.flush()
            lines = []
            for c in corpus:  # pages + lines: ask() checks every quote against the stored page text
                for page in c.doc.pages:
                    page_id = uuid.uuid4()
                    s.add(
                        PageRow(
                            id=page_id,
                            document_id=c.document_id,
                            org_id=org_id,
                            number=page.number,
                            width=page.width,
                            height=page.height,
                            strategy=page.strategy,
                        )
                    )
                    lines += [
                        LineRow(
                            page_id=page_id, document_id=c.document_id, org_id=org_id, number=ln.number, text=ln.text
                        )
                        for ln in page.lines
                    ]
            s.flush()
            s.add_all(lines)
            s.flush()
            for c in corpus:
                index_document(s, org_id, c.document_id, chunk_document(c.doc, c.extraction), embedder)
        results = []
        mode = MODES[pipeline]
        with org_session(org_id, url) as s:
            for q in questions:
                hits = search(s, org_id, q["question"], mode=mode, k=10, embedder=embedder, reranker=reranker)
                res = QuestionResult(q, [(by_id[h.document_id], h.page_from, h.page_to) for h in hits])
                ans = answer(s, org_id, q["question"], mode=mode, k=6, embedder=embedder, reranker=reranker)
                res.answered = ans.answered
                res.citations = [
                    (by_id.get(c.document_id, "?"), c.page, c.verified)
                    for sent in ans.sentences
                    for c in sent.citations
                ]
                results.append(res)
        return results
    finally:
        with system_session(url) as s:
            s.execute(Org.__table__.delete().where(Org.id == org_id))


def aggregate(results: list[QuestionResult], note: str) -> tuple[EvalMetrics, dict[str, float], list[Section]]:
    n = len(results)
    cites = [(r, c) for r in results for c in r.citations]
    metrics = EvalMetrics(
        recall_at_1=ratio(sum(r.hit(1) for r in results), n),
        recall_at_5=ratio(sum(r.hit(5) for r in results), n),
        recall_at_10=ratio(sum(r.hit(10) for r in results), n),
        citation_accuracy=ratio(sum(r.citation_right(*c) for r, c in cites), len(cites)),
        cost_per_doc_usd=0.0,
    )
    per_about: dict[str, list[QuestionResult]] = {}
    for r in results:
        per_about.setdefault(r.row["about"], []).append(r)
    per_field = {k: sum(r.hit(5) for r in v) / len(v) for k, v in per_about.items()}
    about_rows = [
        [
            k,
            str(len(v)),
            f"{ratio(sum(r.hit(1) for r in v), len(v)):.2f}",
            f"{per_field[k]:.2f}",
            f"{ratio(sum(r.hit(10) for r in v), len(v)):.2f}",
        ]
        for k, v in per_about.items()
    ]
    misses = [
        f'- {r.row["id"]} "{r.row["question"]}" gold {r.row["gold_file"]} p{r.row["gold_page"]}; '
        f"top 3: {', '.join(f'{f} p{lo}' for f, lo, _ in r.ranked[:3]) or 'nothing'}"
        for r in results
        if not r.hit(5)
    ]
    sections = [
        Section(
            "How it ran",
            [
                f"- Search: {note}. Corpus indexed in a temporary org in the configured Postgres, deleted afterwards.",
                f"- Answers: extractive (free, no LLM). {sum(r.answered for r in results)}/{n} questions answered, "
                f"{len(cites)} citations in total; a citation counts as right when it is verified (quote on the "
                "page) and points at the gold document and page.",
            ],
        ),
        Section("By question kind", table(["kind", "questions", "Recall@1", "Recall@5", "Recall@10"], about_rows)),
        Section("Questions whose gold page is not in the top 5", misses or ["- none"]),
    ]
    return metrics, per_field, sections

"""Ask a question across documents: every sentence of the answer cites a page, and the citation is checked.

question ──search()──▶ top passages
    │
    ├─ free (extractive): pick the passage sentences that share the most words with the question,
    │                     and quote them as they are
    └─ with an LLMPort:   the model writes sentences from numbered passages and must give, for each,
                          the passage number and the exact words it relied on
    │
    ▼
citation check: are the quoted words really on that page? (the page's lines from the `lines` table)
    yes ──▶ kept, verified=True
    no  ──▶ dropped; a sentence left without a checked citation is dropped too
    nothing left ──▶ answered=False: "No passage in these documents answers that." (never a guess)
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.search import Answer, AnswerSentence, Citation, Hit, SearchMode
from app.ports import BudgetExceeded, CostMeter, EmbeddingPort, LLMPort, ProviderError, RerankerPort
from app.rag.search import effective_mode, search
from app.verify.quotes import normalise, quote_on_page

MAX_SENTENCES = 3
MIN_SENTENCE_WORDS = 3
NO_ANSWER = "No passage in these documents answers that question, so there is no answer to give."
LLM_ESTIMATE_USD = 0.002  # checked against the cap before the call; the real cost is added after
_STOP_TEXT = (
    "a an and are as at be by can do does for from has have how i in is it its me my of on or our "
    "please show tell than that the their there this to was we what when where which who why will with "
    "would you your any all about"
)
STOP_WORDS = frozenset(_STOP_TEXT.split(" "))
_WORD = re.compile(r"[a-z0-9]+(?:[.,%][0-9]+)?%?")
_INLINE_QUOTE = re.compile(r'\[p\.(\d+)\] "(.+)"\s*$')  # written by chunking.fields_text
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


# ---------- words ----------


def stem(word: str) -> str:
    """A crude stemmer, enough for overlap: "terms" = "term", "charged" = "charge"."""
    for suffix in ("ing", "es", "ed", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def terms(text_: str) -> set[str]:
    return {stem(w) for w in _WORD.findall(text_.lower()) if w not in STOP_WORDS}


# ---------- the citation check ----------


@dataclass
class PageTexts:
    """Loads a page's text from the `lines` table once and remembers it (one answer checks many quotes)."""

    session: Session
    org_id: uuid.UUID
    cache: dict[tuple[uuid.UUID, int], str] = field(default_factory=dict)

    def get(self, document_id: uuid.UUID, page: int) -> str:
        key = (document_id, page)
        if key not in self.cache:
            rows = self.session.execute(
                text(
                    """SELECT l.text FROM lines l JOIN pages p ON p.id = l.page_id
                    WHERE l.org_id = :org AND l.document_id = :doc AND p.number = :page
                    ORDER BY l.number"""
                ),
                {"org": self.org_id, "doc": document_id, "page": page},
            )
            self.cache[key] = "\n".join(r.text for r in rows)
        return self.cache[key]


def cite(pages: PageTexts, hit: Hit, quote: str, page: int | None = None) -> Citation:
    """A citation for `quote` in this passage: the first page of the passage that really holds it."""
    candidates = [page] if page is not None else list(range(hit.page_from, hit.page_to + 1))
    for n in candidates:
        if quote_on_page(quote, pages.get(hit.document_id, n)):
            return Citation(document_id=hit.document_id, filename=hit.filename, page=n, quote=quote, verified=True)
    return Citation(document_id=hit.document_id, filename=hit.filename, page=candidates[0], quote=quote, verified=False)


# ---------- free path: extractive ----------


@dataclass(frozen=True)
class Candidate:
    text: str  # what the answer shows
    quote: str  # what must be on the page
    page: int | None  # known page (fields chunk), else any page of the passage
    hit: Hit
    hit_rank: int
    overlap: int


def sentences(passage: str) -> list[tuple[str, str, int | None]]:
    """(shown text, quote, page) units of a passage.

    Lines that continue a sentence (next line starts lower case) are joined first, then split at
    sentence ends. A key-values line 'total: 2592.0 [p.1] "Total 2,592.00"' quotes only its quote.
    """
    units: list[str] = []
    for line in passage.split("\n"):
        line = line.strip()
        joinable = units and not _INLINE_QUOTE.search(units[-1]) and not _INLINE_QUOTE.search(line)
        if joinable and line and line[0].islower() and not units[-1].endswith((".", "!", "?", ":")):
            units[-1] += " " + line
        elif line:
            units.append(line)
    out: list[tuple[str, str, int | None]] = []
    for unit in units:
        inline = _INLINE_QUOTE.search(unit)
        if inline:
            out.append((unit[: inline.start()].strip(), inline.group(2), int(inline.group(1))))
            continue
        out.extend((s, s, None) for s in _SENTENCE_END.split(unit) if s.strip())
    return out


def candidates(question: str, hits: list[Hit]) -> list[Candidate]:
    wanted = terms(question)
    out = []
    for rank, hit in enumerate(hits):
        for shown, quote, page in sentences(hit.text):
            overlap = len(wanted & terms(shown))
            if overlap and len(shown.split()) >= MIN_SENTENCE_WORDS - (1 if page else 0):
                out.append(Candidate(shown, quote, page, hit, rank, overlap))
    return out


def min_overlap(question: str) -> int:
    """How many question words a sentence must share: 1 for short questions, 2 once it has 4+ terms."""
    return 1 if len(terms(question)) < 4 else 2


def extractive(question: str, hits: list[Hit], pages: PageTexts) -> list[AnswerSentence]:
    """The best few sentences, most question words first, then the better-ranked passage."""
    ranked = sorted(candidates(question, hits), key=lambda c: (-c.overlap, c.hit_rank))
    out: list[AnswerSentence] = []
    seen: set[str] = set()
    for c in ranked:
        if c.overlap < min_overlap(question) or len(out) == MAX_SENTENCES:
            break
        if normalise(c.quote) in seen:
            continue
        citation = cite(pages, c.hit, c.quote, c.page)
        if citation.verified:
            seen.add(normalise(c.quote))
            out.append(AnswerSentence(text=c.text, citations=[citation]))
    return out


# ---------- paid path: LLM drafts, code checks ----------

SYSTEM = (
    "You answer questions using ONLY the numbered passages. Every sentence must cite at least one passage "
    "number and copy the exact words from that passage that support it (a short quote, verbatim). "
    'If the passages do not answer the question, return {"answered": false, "sentences": []}. '
    'Reply with JSON: {"answered": true, "sentences": [{"text": "...", "citations": '
    '[{"passage": 1, "quote": "exact words"}]}]}'
)


def llm_prompt(question: str, hits: list[Hit]) -> str:
    blocks = [f"[{i}] {h.filename} p.{h.page_from}\n{h.text}" for i, h in enumerate(hits, start=1)]
    return f"Question: {question}\n\nPassages:\n\n" + "\n\n".join(blocks)


def parse_llm(raw: str, hits: list[Hit], pages: PageTexts) -> list[AnswerSentence]:
    """Keep only citations whose quote is on the cited page, and only sentences that keep one."""
    data = json.loads(raw)
    out = []
    for s in data.get("sentences", []) if data.get("answered", True) else []:
        kept = []
        for c in s.get("citations", []):
            n, quote = c.get("passage"), str(c.get("quote", ""))
            if isinstance(n, int) and 1 <= n <= len(hits) and quote.strip():
                citation = cite(pages, hits[n - 1], quote)
                if citation.verified:
                    kept.append(citation)
        if kept and str(s.get("text", "")).strip():
            out.append(AnswerSentence(text=str(s["text"]).strip(), citations=kept))
    return out


def with_llm(
    question: str, hits: list[Hit], pages: PageTexts, llm: LLMPort, meter: CostMeter
) -> tuple[list[AnswerSentence], float]:
    meter.ensure(LLM_ESTIMATE_USD)
    response = llm.complete_json(SYSTEM, llm_prompt(question, hits))
    meter.add(response.cost_usd)
    return parse_llm(response.text, hits, pages), response.cost_usd


# ---------- entry point ----------


def answer(
    session: Session,
    org_id: uuid.UUID,
    question: str,
    *,
    mode: SearchMode = "keyword",
    k: int = 6,
    document_ids: list[uuid.UUID] | None = None,
    case_id: uuid.UUID | None = None,
    doc_type: str | None = None,
    embedder: EmbeddingPort | None = None,
    reranker: RerankerPort | None = None,
    llm: LLMPort | None = None,
    meter: CostMeter | None = None,
) -> Answer:
    """Search, then answer from the passages only. A failed or over-budget LLM call falls back to extractive."""
    ran = effective_mode(mode, embedder, reranker)
    hits = search(
        session,
        org_id,
        question,
        mode=mode,
        k=k,
        document_ids=document_ids,
        case_id=case_id,
        doc_type=doc_type,
        embedder=embedder,
        reranker=reranker,
    )
    base = Answer(question=question, passages=hits, mode=ran)
    if not hits:
        return no_answer(base)
    pages = PageTexts(session, org_id)
    if llm is not None and meter is not None:
        drafted = _try(lambda: with_llm(question, hits, pages, llm, meter))
        if drafted is not None:
            found, cost = drafted
            base = base.model_copy(update={"method": "llm", "cost_usd": cost})
            return base.model_copy(update={"sentences": found}) if found else no_answer(base)
    found = extractive(question, hits, pages)
    return base.model_copy(update={"sentences": found}) if found else no_answer(base)


def _try(call: Callable[[], tuple[list[AnswerSentence], float]]) -> tuple[list[AnswerSentence], float] | None:
    """The LLM path, or None when it is over budget, failed, or did not return valid JSON."""
    try:
        return call()
    except (BudgetExceeded, ProviderError, ValueError, AttributeError, TypeError):
        return None


def no_answer(base: Answer) -> Answer:
    return base.model_copy(update={"answered": False, "sentences": [AnswerSentence(text=NO_ANSWER)]})

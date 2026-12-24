"""Ask a question over the org's documents and get an answer with citations (page + quote).

    question ─▶ search (keyword, or hybrid when embeddings are on, + rerank when that is on)
             ─▶ answer: extractive (free: quotes the best passages) or LLM (paid, only when switched on)
             ─▶ every citation is checked: the quote must really be on the cited page

Which modes are offered depends on the org's provider switches, so the UI never shows a mode that
would silently fall back.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.core.config import Settings
from app.domain.search import Answer, SearchMode
from app.ports import CostMeter
from app.providers.embeddings import make_embedder
from app.providers.factory import make_llm
from app.providers.rerank import make_reranker
from app.rag.ask import answer
from app.repositories.accounts import MembersRepository
from app.repositories.operations import UsageRepository
from app.schemas import api
from app.services.orgs import spend_cap
from app.services.providers import provider_statuses


def modes(session: Session, ctx: OrgContext, settings: Settings) -> api.SearchModesOut:
    org = MembersRepository(session, ctx.org_id).org()
    on = {p.key: p.enabled for p in provider_statuses(settings, org.settings or {})}
    available: list[SearchMode] = ["keyword"]
    if on.get("embeddings"):
        available.append("hybrid")
        if on.get("rerank"):
            available.append("hybrid_rerank")
    # Measured on the SYNTHETIC questions (EVAL.md): BM25 keyword R@5 0.95, hybrid with the small local
    # embedder 0.68, hybrid + rerank 0.95 with a better R@1. So hybrid alone is never the default.
    default: SearchMode = "hybrid_rerank" if "hybrid_rerank" in available else "keyword"
    return api.SearchModesOut(available=available, default=default)


def ask(session: Session, ctx: OrgContext, settings: Settings, body: api.AskRequest) -> Answer:
    org = MembersRepository(session, ctx.org_id).org()
    org_settings = org.settings or {}
    meter = CostMeter(spend_cap(session, settings, org))
    wants_vectors = body.mode != "keyword"
    embedder = make_embedder(settings, org_settings) if wants_vectors else None
    reranker = make_reranker(settings, org_settings) if body.mode == "hybrid_rerank" else None
    result = answer(
        session,
        ctx.org_id,
        body.question,
        mode=body.mode,
        k=body.k,
        document_ids=body.document_ids,
        case_id=body.case_id,
        doc_type=body.doc_type,
        embedder=embedder,
        reranker=reranker,
        llm=make_llm(settings, org_settings, meter),
        meter=meter,
    )
    UsageRepository(session, ctx.org_id).add(datetime.now(UTC).date(), cost_usd=result.cost_usd)
    return result

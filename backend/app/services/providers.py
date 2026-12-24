"""Which readers and models this org can use, and the switches for the paid ones.

A paid provider runs only when BOTH are true:
    configured  the server has its key and a dollar cap (settings: LLM_PROVIDER, LLM_API_KEY, LLM_MAX_COST_USD)
    enabled     an admin of this org switched it on (org.settings["llm_enabled"], ...)
Free providers (text layer, RapidOCR, label rules, keyword search) are always on when configured.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.core.config import Settings
from app.repositories.accounts import MembersRepository
from app.schemas import api
from app.services import events
from app.services.errors import Forbidden

SWITCHES = ("llm_enabled", "vlm_enabled", "embeddings_enabled", "rerank_enabled")


def provider_statuses(settings: Settings, org_settings: dict[str, Any]) -> list[api.ProviderStatus]:
    on = {k: bool(org_settings.get(k, k == "embeddings_enabled")) for k in SWITCHES}
    emb_configured = settings.embedding_provider == "local" or (
        settings.embedding_provider == "openai" and bool(settings.embedding_api_key)
    )
    emb_paid = settings.embedding_provider == "openai"
    ocr_on = settings.ocr_engine != "off"
    return [
        api.ProviderStatus(
            key="text",
            name="PDF text layer (pypdf)",
            paid=False,
            configured=True,
            enabled=True,
            note="exact text when the PDF has one",
        ),
        api.ProviderStatus(
            key="ocr",
            name="RapidOCR (local)",
            paid=False,
            configured=ocr_on,
            enabled=ocr_on,
            note="scans and photos, runs on CPU" if ocr_on else "OCR_ENGINE=off on this server",
        ),
        api.ProviderStatus(
            key="rules",
            name="Label rules + table reader",
            paid=False,
            configured=True,
            enabled=True,
            note="fills fields from printed labels",
        ),
        api.ProviderStatus(
            key="keyword_search",
            name="Postgres full-text (BM25-style)",
            paid=False,
            configured=True,
            enabled=True,
        ),
        api.ProviderStatus(
            key="llm",
            name=f"LLM ({settings.llm_model})",
            paid=True,
            configured=settings.paid_llm_on,
            enabled=settings.paid_llm_on and on["llm_enabled"],
            note="" if settings.paid_llm_on else "needs LLM_PROVIDER, LLM_API_KEY and LLM_MAX_COST_USD on the server",
        ),
        api.ProviderStatus(
            key="vlm",
            name=f"Vision model ({settings.vlm_model})",
            paid=True,
            configured=settings.paid_vlm_on,
            enabled=settings.paid_vlm_on and on["vlm_enabled"],
            note="only for pages OCR reads poorly" if settings.paid_vlm_on else "needs VLM_PROVIDER and a key",
        ),
        api.ProviderStatus(
            key="embeddings",
            name=f"Embeddings ({settings.embedding_model})",
            paid=emb_paid,
            configured=emb_configured,
            enabled=emb_configured and on["embeddings_enabled"],
            note="local model, free" if settings.embedding_provider == "local" else "",
        ),
        api.ProviderStatus(
            key="rerank",
            name="Reranker (local)",
            paid=False,
            configured=settings.rerank_provider != "off",
            enabled=settings.rerank_provider != "off" and on["rerank_enabled"],
        ),
        api.ProviderStatus(
            key="azure_di",
            name="Azure Document Intelligence",
            paid=True,
            configured=False,
            enabled=False,
            note="no adapter in this build",
        ),
        api.ProviderStatus(
            key="llmwhisperer",
            name="LLMWhisperer",
            paid=True,
            configured=False,
            enabled=False,
            note="no adapter in this build",
        ),
    ]


def list_providers(session: Session, ctx: OrgContext, settings: Settings) -> list[api.ProviderStatus]:
    org = MembersRepository(session, ctx.org_id).org()
    return provider_statuses(settings, org.settings or {})


def update_providers(
    session: Session, ctx: OrgContext, settings: Settings, body: api.ProvidersUpdate
) -> list[api.ProviderStatus]:
    if body.spend_cap_usd is not None and ctx.role != "owner":
        raise Forbidden("only an owner can change the monthly spend cap (it is billing)")
    org = MembersRepository(session, ctx.org_id).org()
    changes = body.model_dump(exclude_none=True)
    # Reassign (not mutate) so SQLAlchemy sees the JSONB column changed.
    org.settings = {**(org.settings or {}), **changes}
    session.flush()
    if changes:
        text = ", ".join(f"{k}={v}" for k, v in changes.items())
        events.record(session, ctx.org_id, "providers.updated", text, actor_id=ctx.user_id, data=changes)
    return provider_statuses(settings, org.settings)

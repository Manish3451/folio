"""Build the document-AI providers from settings. The ONE place that decides whether a paid call may run.

    make_llm(settings, org_settings, meter)
        settings.paid_llm_on?   (provider set, API key set, cap > 0)   no ─▶ None (free path)
        org_settings["llm_enabled"]?   (the org's admin switched it on) no ─▶ None
        ─▶ OpenAICompatibleLLM(..., meter)   every call checked against the meter's cap

A key alone is not permission to spend: both the server owner (settings) and the org admin
(org_settings) must opt in.
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.ports import CostMeter, LLMPort, OCRPort, VLMPort
from app.providers.ocr_rapid import RapidOCRAdapter
from app.providers.openai_compat import OpenAICompatibleLLM, OpenAICompatibleVLM

OPENROUTER_URL = "https://openrouter.ai/api/v1"
OPENAI_URL = "https://api.openai.com/v1"


def make_ocr(settings: Settings) -> OCRPort | None:
    return RapidOCRAdapter() if settings.ocr_engine == "rapidocr" else None


def _endpoint(settings: Settings, provider: str, model: str) -> tuple[str, str]:
    """OpenAI's own API wants "gpt-4o-mini", OpenRouter wants "openai/gpt-4o-mini"."""
    if provider == "openai":
        base = OPENAI_URL if settings.llm_base_url.rstrip("/") == OPENROUTER_URL else settings.llm_base_url
        return base, model.removeprefix("openai/")
    return settings.llm_base_url, model


def make_llm(settings: Settings, org_settings: dict[str, Any], meter: CostMeter) -> LLMPort | None:
    if not (settings.paid_llm_on and org_settings.get("llm_enabled")):
        return None
    base, model = _endpoint(settings, settings.llm_provider, settings.llm_model)
    return OpenAICompatibleLLM(api_key=settings.llm_api_key, model=model, meter=meter, base_url=base)


def make_vlm(settings: Settings, org_settings: dict[str, Any], meter: CostMeter) -> VLMPort | None:
    if not (settings.paid_vlm_on and org_settings.get("vlm_enabled")):
        return None
    base, model = _endpoint(settings, settings.vlm_provider, settings.vlm_model)
    return OpenAICompatibleVLM(api_key=settings.llm_api_key, model=model, meter=meter, base_url=base)

"""Ports: the small interfaces the core code depends on. Adapters (app/providers, app/storage, app/auth,
app/worker) implement them; tests pass fakes. Swapping RapidOCR for Azure, or local disk for Supabase
Storage, means writing one adapter, not touching the pipeline.

    pipeline ──uses──▶ OCRPort ◀──implements── RapidOCRAdapter        (free, default)
                       VLMPort ◀──implements── OpenAICompatibleVLM    (paid, off)
                       LLMPort ◀──implements── OpenAICompatibleLLM    (paid, off)
                 EmbeddingPort ◀──implements── FastEmbedAdapter       (free, default) / OpenAIEmbeddings (paid)
                   StoragePort ◀──implements── LocalDiskStorage / SupabaseStorage
                      AuthPort ◀──implements── DevAuth / SupabaseJWTAuth
                 JobDispatcher ◀──implements── InlineDispatcher / ModalDispatcher
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.parsed import Line


class BudgetExceeded(Exception):
    """A paid call would go over the dollar cap. Callers fall back to the free path."""


class ProviderError(Exception):
    """A provider failed after retries. Callers fall back to the free path and record a warning."""


class CostMeter:
    """Adds up spend and refuses any call that would cross the cap (cap 0 = nothing paid can run)."""

    def __init__(self, cap_usd: float) -> None:
        self.cap_usd = cap_usd
        self.spent_usd = 0.0

    def ensure(self, estimate_usd: float) -> None:
        if self.spent_usd + estimate_usd > self.cap_usd:
            raise BudgetExceeded(f"would spend ${self.spent_usd + estimate_usd:.4f}, cap is ${self.cap_usd:.2f}")

    def add(self, usd: float) -> None:
        self.spent_usd += usd


# ---------------- document AI ----------------


@dataclass
class OCRPage:
    """What an OCR engine saw on one image: lines with boxes in PIXELS of that image."""

    width: int
    height: int
    lines: list[Line]  # boxes in pixels; the reader converts to 0..1
    angle: float = 0.0


class OCRPort(Protocol):
    name: str

    def read_image(self, png: bytes) -> OCRPage: ...


@dataclass
class LLMResponse:
    text: str
    cost_usd: float
    model: str


class LLMPort(Protocol):
    """A chat model that returns JSON text. Paid: every call goes through a CostMeter."""

    name: str

    def complete_json(self, system: str, user: str, *, schema: dict[str, Any] | None = None) -> LLMResponse: ...


class VLMPort(Protocol):
    """A vision model that reads page images into lines of text (and can answer with JSON)."""

    name: str

    def read_pages(self, pngs: list[bytes]) -> tuple[list[list[str]], float]:
        """Returns, per image, its lines of text in reading order, and the cost in USD."""
        ...


class EmbeddingPort(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class RerankerPort(Protocol):
    name: str

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        """A relevance score per text (higher is better), same order as given."""
        ...


# ---------------- platform ----------------


class StoragePort(Protocol):
    """Where originals and rendered page images live. Paths look like orgs/{org}/documents/{doc}/original.pdf"""

    def put(self, path: str, data: bytes, content_type: str) -> None: ...

    def get(self, path: str) -> bytes: ...

    def delete_prefix(self, prefix: str) -> None: ...

    def signed_url(self, path: str, expires_in: int = 300) -> str: ...


@dataclass
class Identity:
    """Who is calling, after the token was checked. Org membership is looked up separately."""

    user_id: uuid.UUID
    email: str
    name: str = ""


class AuthPort(Protocol):
    def authenticate(self, token: str) -> Identity:
        """Raise app.auth.errors.AuthError on a missing, bad or expired token."""
        ...


class JobDispatcher(Protocol):
    """Hands a queued job to whatever runs the worker. The jobs table is the source of truth, so a lost
    notification is only a delay: the sweep picks the job up."""

    def notify(self, job_id: uuid.UUID) -> None: ...

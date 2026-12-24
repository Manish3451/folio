"""Embedding adapters: text -> 384 numbers that place similar meanings close together.

FastEmbedAdapter   free, local CPU: BAAI/bge-small-en-v1.5 (ONNX, ~130 MB, downloaded once into
                   settings.model_cache_dir). Default.
OpenAIEmbeddings   paid: text-embedding-3-small asked for dimensions=384 so its vectors fit the same
                   chunks.embedding column. Every call goes through a CostMeter.

make_embedder(settings, org_settings)
    embedding_provider "off"    -> None (keyword search only)
    "local"                     -> FastEmbedAdapter (one model per process, loaded on first use)
    "openai"                    -> OpenAIEmbeddings only when a key is set AND the org enabled it,
                                   else None. Never a silent swap to local: vectors from two models
                                   live in different spaces and must not be mixed in one index.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from app.core.config import EMBEDDING_DIM, Settings
from app.ports import CostMeter, EmbeddingPort, ProviderError

OPENAI_MODEL = "text-embedding-3-small"
OPENAI_USD_PER_MILLION_TOKENS = 0.02  # OpenAI list price for text-embedding-3-small
CHARS_PER_TOKEN = 4  # rough, only for the budget check before the call


@lru_cache(maxsize=2)
def _load_fastembed(model_name: str, cache_dir: str) -> Any:
    """Load the ONNX model once per process (a few seconds the first time; later calls reuse it)."""
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=model_name, cache_dir=cache_dir)


class FastEmbedAdapter:
    dim = EMBEDDING_DIM

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.name = f"fastembed:{model_name}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = _load_fastembed(self.model_name, str(self.cache_dir))
        return [vector.tolist() for vector in model.embed(texts)]


class OpenAIEmbeddings:
    """Paid. Tested only with httpx.MockTransport; it runs for real only with a key and the org's OK."""

    dim = EMBEDDING_DIM

    def __init__(
        self,
        api_key: str,
        meter: CostMeter,
        *,
        model: str = OPENAI_MODEL,
        base_url: str = "https://api.openai.com/v1",
        dimensions: int = EMBEDDING_DIM,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = f"openai:{model}"
        self.model = model
        self.dimensions = dimensions
        self.meter = meter
        self._client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30.0,
            transport=transport,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        estimate = sum(len(t) for t in texts) / CHARS_PER_TOKEN * OPENAI_USD_PER_MILLION_TOKENS / 1_000_000
        self.meter.ensure(estimate)
        body = {"model": self.model, "input": texts, "dimensions": self.dimensions}
        try:
            response = self._client.post("/embeddings", json=body)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError(f"embeddings call failed: {e}") from e
        tokens = int(data.get("usage", {}).get("total_tokens", 0))
        self.meter.add(tokens * OPENAI_USD_PER_MILLION_TOKENS / 1_000_000)
        rows = sorted(data["data"], key=lambda row: row["index"])
        return [list(map(float, row["embedding"])) for row in rows]


def make_embedder(
    settings: Settings, org_settings: dict[str, Any], meter: CostMeter | None = None
) -> EmbeddingPort | None:
    """The embedder this org may use right now, or None for keyword-only search."""
    if settings.embedding_provider == "local":
        return FastEmbedAdapter(settings.embedding_model, settings.model_cache_dir)
    if (
        settings.embedding_provider == "openai"
        and settings.embedding_api_key
        and org_settings.get("embeddings_enabled")
    ):
        return OpenAIEmbeddings(settings.embedding_api_key, meter or CostMeter(settings.llm_max_cost_usd))
    return None

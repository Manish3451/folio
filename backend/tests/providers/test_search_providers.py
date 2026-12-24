"""Embedding and rerank providers. The paid one runs only against httpx.MockTransport (never the network)."""

from __future__ import annotations

import json
import os
import time

import httpx
import pytest

from app.core.config import EMBEDDING_DIM, Settings
from app.ports import BudgetExceeded, CostMeter, ProviderError
from app.providers.embeddings import FastEmbedAdapter, OpenAIEmbeddings, make_embedder
from app.providers.rerank import CrossEncoderReranker, LexicalReranker, make_reranker


def _openai(handler, meter: CostMeter | None = None) -> OpenAIEmbeddings:
    return OpenAIEmbeddings("sk-test", meter or CostMeter(1.0), transport=httpx.MockTransport(handler))


def test_openai_embeddings_request_and_cost() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        data = [{"index": 1, "embedding": [0.2] * EMBEDDING_DIM}, {"index": 0, "embedding": [0.1] * EMBEDDING_DIM}]
        return httpx.Response(200, json={"data": data, "usage": {"total_tokens": 1000}})

    meter = CostMeter(1.0)
    vectors = _openai(handler, meter).embed(["a", "b"])
    assert seen["body"] == {"model": "text-embedding-3-small", "input": ["a", "b"], "dimensions": 384}
    assert seen["auth"] == "Bearer sk-test"
    assert vectors[0][0] == 0.1 and vectors[1][0] == 0.2  # back in input order
    assert meter.spent_usd == pytest.approx(1000 * 0.02 / 1_000_000)


def test_openai_embeddings_budget_and_errors() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(BudgetExceeded):
        _openai(handler, CostMeter(0.0)).embed(["hello"])
    assert calls == []  # refused before any request
    with pytest.raises(ProviderError):
        _openai(handler).embed(["hello"])
    assert _openai(handler).embed([]) == []


def test_make_embedder_choices(tmp_path) -> None:
    local = make_embedder(Settings(embedding_provider="local", model_cache_dir=tmp_path), {})
    assert isinstance(local, FastEmbedAdapter) and local.dim == 384
    assert make_embedder(Settings(embedding_provider="off"), {}) is None
    paid = Settings(embedding_provider="openai", embedding_api_key="sk-x")
    assert make_embedder(paid, {}) is None  # org has not enabled it
    assert make_embedder(Settings(embedding_provider="openai"), {"embeddings_enabled": True}) is None  # no key
    assert isinstance(make_embedder(paid, {"embeddings_enabled": True}), OpenAIEmbeddings)


def test_lexical_reranker_prefers_matching_passages() -> None:
    scores = LexicalReranker().rerank(
        "late fee overdue", ["Overdue balances accrue a late fee of 1.5%.", "Delivery by courier.", ""]
    )
    assert scores[0] > scores[1] == scores[2] == 0
    assert LexicalReranker().rerank("x", []) == []


def test_make_reranker_off_and_fallback(monkeypatch, tmp_path) -> None:
    assert make_reranker(Settings(rerank_provider="off"), {}) is None
    assert make_reranker(Settings(rerank_provider="local"), {"rerank_enabled": False}) is None

    def no_model(*args):
        raise OSError("offline")

    monkeypatch.setattr("app.providers.rerank._load_cross_encoder", no_model)
    assert isinstance(make_reranker(Settings(rerank_provider="local", model_cache_dir=tmp_path), {}), LexicalReranker)


@pytest.mark.skipif(
    os.environ.get("FOLIO_TEST_FASTEMBED") != "1", reason="set FOLIO_TEST_FASTEMBED=1 to load real models"
)
def test_real_fastembed_models_load_and_rank() -> None:
    settings = Settings()
    start = time.perf_counter()
    emb = FastEmbedAdapter(settings.embedding_model, settings.model_cache_dir)
    q, good, bad = emb.embed(["what are the payment terms", "Terms: net 30 from invoice date.", "A photo of a cat."])
    print(f"\nfastembed {settings.embedding_model} first embed: {time.perf_counter() - start:.2f} s")
    assert len(q) == EMBEDDING_DIM

    def cos(a, b):
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert cos(q, good) > cos(q, bad)

    start = time.perf_counter()
    rr = make_reranker(Settings(rerank_provider="local"), {})
    assert isinstance(rr, CrossEncoderReranker)
    scores = rr.rerank("what are the payment terms", ["Terms: net 30 from invoice date.", "A photo of a cat."])
    print(f"cross-encoder load + rerank: {time.perf_counter() - start:.2f} s")
    assert scores[0] > scores[1]

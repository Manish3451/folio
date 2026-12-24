"""Rerankers: re-score the fused search candidates by reading the question and each passage together.

Which one runs (both free, both local):

    CrossEncoderReranker  fastembed 0.10 TextCrossEncoder with Xenova/ms-marco-MiniLM-L-6-v2
                          (~80 MB ONNX, trained on MS MARCO question -> passage relevance). Chosen because
                          it is the smallest cross-encoder fastembed ships and runs fine on CPU for 30
                          candidates. Used when settings.rerank_provider == "local" and the model loads.
    LexicalReranker       BM25 computed over the candidate set itself. Deterministic, no download. Used
                          when the cross-encoder cannot be loaded (offline, no model cache), so
                          "hybrid + rerank" still means something instead of failing.

    hits (fused top 30) ──rerank(query, texts)──▶ a score per text ──▶ sorted, top k
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any

from app.core.config import Settings
from app.ports import RerankerPort

log = logging.getLogger(__name__)
CROSS_ENCODER_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
_WORD = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=1)
def _load_cross_encoder(model_name: str, cache_dir: str) -> Any:
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(model_name=model_name, cache_dir=cache_dir)


class CrossEncoderReranker:
    def __init__(self, model: Any, model_name: str = CROSS_ENCODER_MODEL) -> None:
        self._model = model
        self.name = f"fastembed:{model_name}"

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, texts)] if texts else []


class LexicalReranker:
    """BM25 (k1=1.2, b=0.75) with document frequencies taken from the candidates only."""

    name = "bm25-candidates"
    k1 = 1.2
    b = 0.75

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        docs = [_WORD.findall(t.lower()) for t in texts]
        if not docs:
            return []
        avg_len = sum(len(d) for d in docs) / len(docs) or 1.0
        df = Counter(w for d in docs for w in set(d))
        n = len(docs)
        scores = []
        for d in docs:
            tf = Counter(d)
            score = 0.0
            for w in set(_WORD.findall(query.lower())):
                if tf[w]:
                    idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                    norm = tf[w] + self.k1 * (1 - self.b + self.b * len(d) / avg_len)
                    score += idf * tf[w] * (self.k1 + 1) / norm
            scores.append(round(score, 6))
        return scores


def make_reranker(settings: Settings, org_settings: dict[str, Any]) -> RerankerPort | None:
    """None when reranking is off; the cross-encoder when it loads; else the lexical fallback."""
    if settings.rerank_provider != "local" or org_settings.get("rerank_enabled") is False:
        return None
    try:
        return CrossEncoderReranker(_load_cross_encoder(CROSS_ENCODER_MODEL, str(settings.model_cache_dir)))
    except Exception as e:  # offline or no cache: keep reranking, deterministically
        log.warning("cross-encoder %s not available (%s); using BM25 over the candidates", CROSS_ENCODER_MODEL, e)
        return LexicalReranker()

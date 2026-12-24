"""Which document type is this? Free keyword scores first, a model only when they are unsure,
and an explicit "unknown" instead of a guess.

    for each DocSchema:  score = 0.7 × keyword part + 0.3 × label part        (both 0..1)
        keyword part = distinct keywords found / 4  (capped at 1: four clear signs are plenty)
        label part   = share of the schema's fields whose label appears at the start of a line
    best ≥ 0.8 and ahead of the runner-up by ≥ 0.2  ─▶ that type, "no model needed"
    else an LLM is given?                           ─▶ ask it (paid, guarded by the CostMeter)
    else best ≥ 0.45 and ahead by ≥ 0.15            ─▶ that type, lower confidence
    else                                            ─▶ "unknown" (a person decides)

Why "unknown" matters: a vendor letter forced into "invoice" would get a made-up total. Saying
"I don't know" sends it to review instead.
"""

from __future__ import annotations

import re

from app.docai.jsonreply import page_text, parse_json
from app.docai.values import label_pattern, norm
from app.domain.extraction import Classification
from app.domain.parsed import ParsedDoc
from app.domain.schema import UNKNOWN_TYPE, DocSchema
from app.ports import BudgetExceeded, CostMeter, LLMPort, ProviderError

SURE_SCORE = 0.8
SURE_MARGIN = 0.2
MIN_SCORE = 0.45
MIN_MARGIN = 0.15
KEYWORDS_FOR_FULL_SCORE = 4
LLM_ESTIMATE_USD = 0.002  # a high guess for one classification call, only used to refuse early

LLM_SYSTEM = """You sort business documents into types. Reply with JSON only:
{"doc_type": "<one of the type names, or unknown>", "confidence": <0..1>}
Use "unknown" when the document is none of the listed types."""


def _has(text: str, phrase: str, at_line_start: bool = False) -> bool:
    prefix = r"(?m)^\s*" if at_line_start else r"(?<![a-z0-9])"
    return re.search(prefix + label_pattern(phrase), text) is not None


def score(doc: ParsedDoc, schema: DocSchema) -> float:
    """How strongly the document looks like this type, 0..1."""
    text = "\n".join(norm(ln.text) for p in doc.pages for ln in p.lines)
    keywords = sum(_has(text, k) for k in set(schema.keywords))
    keyword_part = min(1.0, keywords / KEYWORDS_FOR_FULL_SCORE)
    labelled = [f for f in schema.fields if f.labels]
    hits = sum(any(_has(text, label, at_line_start=True) for label in f.labels) for f in labelled)
    label_part = hits / len(labelled) if labelled else 0.0
    return round(0.7 * keyword_part + 0.3 * label_part, 3)


def _ask_llm(doc: ParsedDoc, schemas: list[DocSchema], llm: LLMPort) -> tuple[str, float]:
    types = "\n".join(f"- {s.doc_type}: {s.title}. {s.description}" for s in schemas)
    reply = llm.complete_json(LLM_SYSTEM, f"Types:\n{types}\n\nDocument:\n<<<\n{page_text(doc, 12_000)}\n>>>")
    data = parse_json(reply.text)
    doc_type = str(data.get("doc_type", UNKNOWN_TYPE))
    if doc_type not in {s.doc_type for s in schemas}:
        doc_type = UNKNOWN_TYPE
    confidence = min(max(float(data.get("confidence", 0.0)), 0.0), 1.0)
    return doc_type, confidence


def classify(
    doc: ParsedDoc, schemas: list[DocSchema], *, llm: LLMPort | None = None, meter: CostMeter | None = None
) -> Classification:
    scores = {s.doc_type: score(doc, s) for s in schemas}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best, best_score = ranked[0] if ranked else (UNKNOWN_TYPE, 0.0)
    margin = best_score - (ranked[1][1] if len(ranked) > 1 else 0.0)
    runner_up = f", next {ranked[1][0]} {ranked[1][1]:.2f}" if len(ranked) > 1 else ""

    if best_score >= SURE_SCORE and margin >= SURE_MARGIN:
        reason = f"{best}, keyword score {best_score:.2f} (above {SURE_SCORE}, no model needed)"
        return Classification(doc_type=best, confidence=best_score, scores=scores, reason=reason)

    note = ""
    if llm is not None:
        try:
            if meter is not None:
                meter.ensure(LLM_ESTIMATE_USD)
            doc_type, confidence = _ask_llm(doc, schemas, llm)  # its cost is counted by the adapter's meter
            reason = (f"{doc_type}, decided by the model ({llm.name}) with confidence {confidence:.2f} "
                      f"because keywords were unsure ({best} {best_score:.2f}{runner_up})")  # fmt: skip
            return Classification(doc_type=doc_type, confidence=confidence, method="llm", scores=scores, reason=reason)
        except (BudgetExceeded, ProviderError, ValueError) as e:
            note = f"; the model could not help ({e})"

    if best_score >= MIN_SCORE and margin >= MIN_MARGIN:
        reason = f"{best}, keyword score {best_score:.2f} (below {SURE_SCORE} but clearly ahead{runner_up}){note}"
        return Classification(doc_type=best, confidence=best_score, scores=scores, reason=reason)
    if not schemas:
        reason = "unknown: this organisation has no document types yet"
    elif best_score < MIN_SCORE:
        reason = f"unknown: best keyword score {best} {best_score:.2f} is below {MIN_SCORE}{note}"
    else:
        reason = f"unknown: {best} {best_score:.2f} is too close to the runner-up{runner_up}{note}"
    return Classification(doc_type=UNKNOWN_TYPE, confidence=round(1 - best_score, 3), scores=scores, reason=reason)

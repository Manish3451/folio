"""Score the claims-synthetic dataset: each packet's documents, then the cross-document case checks.

    packet c07: claim form, policy, 1-2 invoices, medical report
        each file ──process()──▶ type + fields ──compare──▶ field buckets (per doc type)
        all files ──CaseDoc[]──run_case_checks()──▶ did the planted mismatch's rule fail?

What the shared metric names mean for this dataset:
    error_catch_rate   packets with a planted mismatch whose case rule failed
    false_review_rate  clean packets where any case rule failed (a false alarm)
    review_rate        claim documents that ended in review on their own (document-level checks)
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from app.domain.checks import CheckResult
from app.domain.schema import DocSchema
from app.evals.metrics import DocScore, percentile, rates, ratio, score_document
from app.evals.pipeline import Processed, Tools, process
from app.evals.report import Section, pct, table
from app.schemas.api import EvalMetrics


@dataclass
class PacketResult:
    row: dict[str, Any]
    docs: list[tuple[dict[str, Any], Processed, DocScore]] = field(default_factory=list)
    case_checks: list[CheckResult] = field(default_factory=list)

    @property
    def failed_rules(self) -> list[str]:
        return [c.name for c in self.case_checks if c.status == "fail"]

    @property
    def caught(self) -> bool:
        planted = self.row["planted_error"]
        return bool(planted) and planted["check"] in self.failed_rules


def score_packets(
    rows: list[dict[str, Any]],
    root: Path,
    schemas: list[DocSchema],
    tools: Tools,
    today: date,
    on_progress: Callable[[int, int, PacketResult], None] | None = None,
) -> list[PacketResult]:
    from app.verify.case import CaseDoc, run_case_checks
    from app.verify.catalog import default_rules

    by_type = {s.doc_type: s for s in schemas}
    results = []
    for i, row in enumerate(rows, start=1):
        res = PacketResult(row=row)
        case_docs = []
        for truth in row["documents"]:
            path = root / truth["file"]
            p = process(path.read_bytes(), path.name, schemas, tools, today)
            extracted = p.data if p.doc_type == truth["doc_type"] else None
            res.docs.append((truth, p, score_document(extracted, truth["fields"], by_type[truth["doc_type"]])))
            if p.extraction is not None:
                case_docs.append(CaseDoc(uuid.uuid4(), path.name, p.doc_type, p.extraction.data, p.extraction.fields))
        res.case_checks = run_case_checks(case_docs, default_rules("case"))
        results.append(res)
        if on_progress:
            on_progress(i, len(rows), res)
    return results


def aggregate(results: list[PacketResult], cost_usd: float) -> tuple[EvalMetrics, dict[str, float], list[Section]]:
    counts: Counter[str] = Counter()
    per_field: dict[str, Counter[str]] = {}
    cells = right = docs = exact = valid = typed = reviewed = 0
    latencies: list[float] = []
    for res in results:
        for truth, p, score in res.docs:
            docs += 1
            exact += score.exact
            valid += bool(p.extraction and p.extraction.valid)
            typed += p.doc_type == truth["doc_type"]
            reviewed += p.status == "needs_review"
            latencies.append(p.seconds)
            counts.update(score.buckets.values())
            for name, b in score.buckets.items():
                per_field.setdefault(f"{truth['doc_type']}.{name}", Counter())[b] += 1
            for t in score.tables.values():
                cells, right = cells + t.cells, right + t.right
    planted = [r for r in results if r.row["planted_error"]]
    clean = [r for r in results if not r.row["planted_error"]]
    overall = rates(counts)
    metrics = EvalMetrics(
        field_accuracy=overall["accuracy"],
        exact_match=ratio(exact, docs),
        precision=overall["precision"],
        recall=overall["recall"],
        table_accuracy=ratio(right, cells),
        json_validity=ratio(valid, docs),
        error_catch_rate=ratio(sum(r.caught for r in planted), len(planted)),
        false_review_rate=ratio(sum(bool(r.failed_rules) for r in clean), len(clean)),
        review_rate=ratio(reviewed, docs),
        latency_p50_s=percentile(latencies, 50),
        latency_p95_s=percentile(latencies, 95),
        cost_per_doc_usd=cost_usd / docs if docs else None,
    )
    per_field_acc = {k: v for k, c in per_field.items() if (v := rates(c)["accuracy"]) is not None}

    type_rows = []
    for doc_type in ("claim_form", "policy", "invoice", "medical_report"):
        group = [(t, p, s) for r in results for t, p, s in r.docs if t["doc_type"] == doc_type]
        c: Counter[str] = Counter()
        for _, _, s in group:
            c.update(s.buckets.values())
        type_rows.append(
            [
                doc_type,
                str(len(group)),
                pct(ratio(sum(p.doc_type == doc_type for _, p, _ in group), len(group))),
                pct(rates(c)["accuracy"]),
                pct(ratio(sum(p.status == "needs_review" for _, p, _ in group), len(group))),
            ]
        )
    packet_rows = [
        [
            r.row["id"],
            r.row["planted_error"]["kind"] if r.row["planted_error"] else "none",
            ", ".join(r.row["expected"]["failed_case_rules"]) or "-",
            ", ".join(r.failed_rules) or "-",
            "pass" if (r.caught if r.row["planted_error"] else not r.failed_rules) else "FAIL",
        ]
        for r in results
    ]
    field_rows = [[k, pct(v)] for k, v in sorted(per_field_acc.items())]
    misses = [
        f"- {t['file']} ({t['doc_type']}, read as {p.doc_type}): " + "; ".join(s.problems[:6])
        for r in results
        for t, p, s in r.docs
        if s.problems
    ]
    sections = [
        Section(
            "By document type",
            table(["doc type", "documents", "classified right", "field accuracy", "sent to review"], type_rows),
        ),
        Section(
            "Case checks per packet",
            table(["packet", "planted mismatch", "rule that should fail", "rules that failed", "result"], packet_rows),
        ),
        Section("Per field", table(["field", "accuracy"], field_rows)),
        Section("Documents with field errors (first 15)", misses[:15] or ["- none"]),
    ]
    return metrics, per_field_acc, sections

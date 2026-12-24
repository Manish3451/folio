"""Score the invoices-synthetic dataset: field accuracy, tables, JSON validity, planted errors, latency.

    answer_key.jsonl ──for each row──▶ process(file) ──▶ compare with row["fields"] ──▶ InvoiceResult
                                                                   │
                         aggregate ◀────────────────────────────────┘ ──▶ EvalMetrics + report sections

Only rows of kind "invoice" count for the field metrics. The vendor letters (must be "unknown") and the
password-protected PDF (must fail with a clear error) are scored in their own small table.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from app.domain.schema import DocSchema
from app.evals.metrics import DocScore, percentile, rates, ratio, score_document
from app.evals.pipeline import Processed, Tools, check_fires, process
from app.evals.report import Section, pct, secs, table
from app.schemas.api import EvalMetrics


@dataclass
class InvoiceResult:
    row: dict[str, Any]
    processed: Processed
    score: DocScore | None = None
    caught: bool | None = None  # None when no error was planted
    notes: list[str] = field(default_factory=list)

    @property
    def planted(self) -> dict[str, Any] | None:
        return self.row["planted_error"]

    @property
    def status_ok(self) -> bool:
        return self.processed.status == self.row["expected"]["status"]

    @property
    def badness(self) -> int:
        """How wrong this document went, for picking the worst 10 (field slips + table + wrong status)."""
        s = self.score
        slips = sum(b in ("wrong", "missed", "extra") for b in s.buckets.values()) if s else 0
        tables = sum(not t.perfect for t in s.tables.values()) if s else 0
        return slips + tables + 3 * (not self.status_ok)


def caught(row: dict[str, Any], p: Processed) -> bool:
    """A planted error counts as caught when its rule fired; for a blocking rule the invoice must also have
    landed in review with the expected reason (EVAL.md: a future date is only a warning, so it stays done)."""
    planted = row["planted_error"]
    if not check_fires(p, planted["check"]):
        return False
    if planted["blocking"]:
        return (
            p.decision is not None and p.decision.status == "needs_review" and planted["reason"] in p.decision.reasons
        )
    return True


def score_rows(
    rows: list[dict[str, Any]],
    root: Path,
    schemas: list[DocSchema],
    invoice_schema: DocSchema,
    tools: Tools,
    today: date,
    on_progress: Callable[[int, int, InvoiceResult], None] | None = None,
) -> list[InvoiceResult]:
    results: list[InvoiceResult] = []
    for i, row in enumerate(rows, start=1):
        path = root / row["file"]
        p = process(path.read_bytes(), path.name, schemas, tools, today)
        res = InvoiceResult(row=row, processed=p)
        if row["kind"] == "invoice":
            extracted = p.data if p.doc_type == "invoice" else None
            res.score = score_document(extracted, row["fields"], invoice_schema)
            if row["planted_error"]:
                res.caught = caught(row, p)
        results.append(res)
        if on_progress:
            on_progress(i, len(rows), res)
    return results


def _group_stats(group: list[InvoiceResult]) -> list[str]:
    counts: Counter[str] = Counter()
    cells = right = 0
    for r in group:
        counts.update(r.score.buckets.values() if r.score else [])
        for t in r.score.tables.values() if r.score else []:
            cells, right = cells + t.cells, right + t.right
    clean = [r for r in group if not r.planted]
    return [
        str(len(group)),
        pct(rates(counts)["accuracy"]),
        pct(ratio(sum(bool(r.score and r.score.exact) for r in group), len(group))),
        pct(ratio(right, cells)),
        pct(ratio(sum(r.processed.doc_type == "invoice" for r in group), len(group))),
        pct(ratio(sum(r.processed.status == "needs_review" for r in clean), len(clean))),
        secs(percentile([r.processed.seconds for r in group], 50)),
    ]


GROUP_HEADER = [
    "group",
    "invoices",
    "field accuracy",
    "exact match",
    "line item cells",
    "classified invoice",
    "clean sent to review",
    "p50 latency",
]


def aggregate(results: list[InvoiceResult], cost_usd: float) -> tuple[EvalMetrics, dict[str, float], list[Section]]:
    invoices = [r for r in results if r.row["kind"] == "invoice"]
    counts: Counter[str] = Counter()
    per_field: dict[str, Counter[str]] = {}
    cells = right = 0
    for r in invoices:
        assert r.score is not None
        counts.update(r.score.buckets.values())
        for name, b in r.score.buckets.items():
            per_field.setdefault(name, Counter())[b] += 1
        for t in r.score.tables.values():
            cells, right = cells + t.cells, right + t.right
    overall = rates(counts)
    planted = [r for r in invoices if r.planted]
    clean = [r for r in invoices if not r.planted]
    latencies = [r.processed.seconds for r in invoices]
    metrics = EvalMetrics(
        field_accuracy=overall["accuracy"],
        exact_match=ratio(sum(bool(r.score and r.score.exact) for r in invoices), len(invoices)),
        precision=overall["precision"],
        recall=overall["recall"],
        table_accuracy=ratio(right, cells),
        json_validity=ratio(
            sum(bool(r.processed.extraction and r.processed.extraction.valid) for r in invoices), len(invoices)
        ),
        error_catch_rate=ratio(sum(bool(r.caught) for r in planted), len(planted)),
        false_review_rate=ratio(sum(r.processed.status == "needs_review" for r in clean), len(clean)),
        review_rate=ratio(sum(r.processed.status == "needs_review" for r in invoices), len(invoices)),
        latency_p50_s=percentile(latencies, 50),
        latency_p95_s=percentile(latencies, 95),
        cost_per_doc_usd=cost_usd / len(results) if results else None,
    )
    field_rates = {name: rates(c) for name, c in per_field.items()}
    per_field_acc = {name: r["accuracy"] for name, r in field_rates.items() if r["accuracy"] is not None}
    if cells:
        per_field_acc["line_items"] = right / cells

    sections = [
        Section(
            "Per field",
            table(
                ["field", "accuracy", "precision", "recall", "right", "wrong", "missed", "extra", "absent"],
                [
                    [name, pct(fr["accuracy"]), pct(fr["precision"]), pct(fr["recall"])]
                    + [str(per_field[name][b]) for b in ("right", "wrong", "missed", "extra", "absent")]
                    for name, fr in field_rates.items()
                ]
                + [
                    [
                        "line_items (cells)",
                        pct(ratio(right, cells)),
                        "-",
                        "-",
                        str(right),
                        str(cells - right),
                        "-",
                        "-",
                        "-",
                    ]
                ],
            ),
        ),
        Section(
            "By rendition",
            table(
                GROUP_HEADER,
                [
                    [k, *_group_stats([r for r in invoices if r.row["rendition"] == k])]
                    for k in ("clean", "scan", "photo")
                ],
            ),
        ),
        Section(
            "By layout",
            table(
                GROUP_HEADER,
                [
                    [k, *_group_stats([r for r in invoices if r.row["layout"] == k])]
                    for k in dict.fromkeys(r.row["layout"] for r in invoices)
                ],
            ),
        ),
        Section("Planted errors", _planted_lines(planted)),
        Section("Letters and the locked PDF", _special_lines(results)),
        Section("Invoices whose JSON failed the schema", _invalid_lines(invoices)),
        Section("The 10 worst invoices", _worst_lines(invoices)),
        Section("Tiny eval (the EVAL.md cases that run in-process)", tiny_cases(results)),
    ]
    return metrics, per_field_acc, sections


def _planted_lines(planted: list[InvoiceResult]) -> list[str]:
    kinds = dict.fromkeys(r.planted["kind"] for r in planted if r.planted)
    rows = []
    for kind in kinds:
        group = [r for r in planted if r.planted and r.planted["kind"] == kind]
        first = group[0].planted or {}
        rows.append(
            [
                kind,
                first["check"],
                "review" if first["blocking"] else "warning only",
                f"{sum(bool(r.caught) for r in group)}/{len(group)}",
                ", ".join(f"{r.row['id']} ({r.row['rendition']})" for r in group if not r.caught) or "-",
            ]
        )
    lines = table(["planted error", "rule that should fire", "expected effect", "caught", "missed (file)"], rows)
    return lines + [
        "",
        "Caught = the rule fired; for blocking rules the invoice also ended in review with the expected reason.",
    ]


def _special_lines(results: list[InvoiceResult]) -> list[str]:
    rows = []
    for r in results:
        if r.row["kind"] == "invoice":
            continue
        p = r.processed
        if r.row["kind"] == "locked":
            expected, got = "failed, password_protected", f"{p.status}, {p.error_code or '-'} ({p.error or 'no error'})"
            ok = p.error_code == "password_protected"
        else:
            reasons = ", ".join(p.decision.reasons) if p.decision else "-"
            expected, got = "unknown, needs_review", f"{p.doc_type}, {p.status} ({reasons})"
            ok = p.doc_type == "unknown" and p.status == "needs_review"
        rows.append([r.row["id"], r.row["kind"], r.row["rendition"], expected, got, "pass" if ok else "FAIL"])
    return table(["file", "kind", "rendition", "expected", "got", "result"], rows)


def _invalid_lines(invoices: list[InvoiceResult]) -> list[str]:
    """JSON validity misses, with the validator's words. A planted missing invoice number SHOULD be invalid."""
    out = []
    for r in invoices:
        ext = r.processed.extraction
        if ext and ext.valid:
            continue
        why = "; ".join(ext.validation_errors[:3]) if ext else f"no extraction (type {r.processed.doc_type})"
        planted = f", planted {r.planted['kind']}" if r.planted else ""
        out.append(f"- {r.row['file']} ({r.row['layout']}, {r.row['rendition']}{planted}): {why}")
    return out or ["- none"]


def _worst_lines(invoices: list[InvoiceResult]) -> list[str]:
    worst = sorted(invoices, key=lambda r: -r.badness)[:10]
    out: list[str] = []
    for r in worst:
        if r.badness == 0:
            break
        p = r.processed
        reasons = ", ".join(p.decision.reasons) if p.decision else p.error_code or "-"
        strategy = "/".join(p.strategies) or "-"
        out.append(
            f"- **{r.row['file']}** ({r.row['layout']}, {r.row['rendition']}, read by {strategy}, "
            f"type {p.doc_type}): status {p.status} [{reasons}], expected {r.row['expected']['status']}"
            + (f"; planted {r.planted['kind']} caught={r.caught}" if r.planted else "")
        )
        out += [f"  - {line}" for line in (r.score.problems if r.score else [])[:8]]
    return out or ["- none: every invoice was fully right"]


def _first(results: list[InvoiceResult], test: Callable[[InvoiceResult], bool]) -> InvoiceResult | None:
    return next((r for r in results if test(r)), None)


def _fields_line(r: InvoiceResult) -> str:
    b = r.score.buckets.values() if r.score else []
    return f"{sum(x in ('right', 'absent') for x in b)}/{len(b)} fields right"


def _status_line(r: InvoiceResult) -> str:
    p = r.processed
    reasons = ", ".join(p.decision.reasons) if p.decision else p.error_code or ""
    warns = [c.name for c in p.checks if c.status == "warn"]
    return f"{p.status}" + (f" [{reasons}]" if reasons else "") + (f", warnings: {', '.join(warns)}" if warns else "")


def tiny_cases(results: list[InvoiceResult]) -> list[str]:
    """EVAL.md's tiny cases, each answered by the FIRST matching file of this run (so it is reproducible).
    Case 8 (Idempotency-Key) is an API behaviour and is not part of this in-process run."""
    inv = [r for r in results if r.row["kind"] == "invoice"]
    clean = [r for r in inv if not r.planted]

    def planted(kind: str) -> InvoiceResult | None:
        return _first(inv, lambda r: bool(r.planted) and r.planted["kind"] == kind)

    cases: list[
        tuple[str, str, InvoiceResult | None, Callable[[InvoiceResult], bool], Callable[[InvoiceResult], str]]
    ] = [
        (
            "clean text PDF invoice (classic layout)",
            "status done, every field right",
            _first(clean, lambda r: r.row["rendition"] == "clean" and r.row["layout"] == "classic_left"),
            lambda r: r.processed.status == "done" and bool(r.score and r.score.exact),
            lambda r: f"{_status_line(r)}; {_fields_line(r)}",
        ),
        (
            "office scan invoice",
            "status done, OCR strategy on page 1",
            _first(clean, lambda r: r.row["rendition"] == "scan"),
            lambda r: r.processed.status == "done" and r.processed.strategies[:1] == ["ocr"],
            lambda r: f"{_status_line(r)}; page 1 read by {'/'.join(r.processed.strategies) or '-'}; {_fields_line(r)}",
        ),
        (
            "tilted phone photo invoice",
            'fields right, or needs_review "low confidence"',
            _first(clean, lambda r: r.row["rendition"] == "photo"),
            lambda r: (
                bool(r.score and r.score.exact)
                or bool(r.processed.decision and "low confidence" in r.processed.decision.reasons)
            ),
            lambda r: f"{_status_line(r)}; {_fields_line(r)}",
        ),
        (
            "total wrong by swapped digits",
            "needs_review, reason arithmetic",
            planted("swapped_total"),
            lambda r: bool(r.caught),
            _status_line,
        ),
        (
            "line items do not add up to subtotal",
            "needs_review, reason arithmetic",
            planted("lines_mismatch"),
            lambda r: bool(r.caught),
            _status_line,
        ),
        (
            "invoice number missing",
            "needs_review, reason missing field",
            planted("missing_invoice_number"),
            lambda r: bool(r.caught),
            _status_line,
        ),
        (
            "issue date in the future",
            "warning dates.not_future",
            planted("future_issue_date"),
            lambda r: bool(r.caught),
            _status_line,
        ),
        (
            "vendor letter (not an invoice)",
            "type unknown, needs_review",
            _first(results, lambda r: r.row["kind"] == "letter"),
            lambda r: r.processed.doc_type == "unknown" and r.processed.status == "needs_review",
            lambda r: f"type {r.processed.doc_type}, {_status_line(r)}",
        ),
        (
            "password-protected PDF",
            "status failed, clear error",
            _first(results, lambda r: r.row["kind"] == "locked"),
            lambda r: r.processed.error_code == "password_protected",
            lambda r: (
                f"failed, {r.processed.error_code}: {r.processed.error}" if r.processed.error_code else _status_line(r)
            ),
        ),
    ]
    rows, passed, ran = [], 0, 0
    for name, expected, r, ok, got in cases:
        if r is None:
            rows.append([name, expected, "no such file in this run", "-"])
            continue
        ran += 1
        passed += ok(r)
        rows.append([f"{name} ({r.row['file']})", expected, got(r), "pass" if ok(r) else "FAIL"])
    return table(["input (SYNTHETIC)", "expected", "got", "pass?"], rows) + ["", f"Score: {passed} / {ran}."]

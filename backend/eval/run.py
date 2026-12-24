"""Score a pipeline on a SYNTHETIC dataset, print the metrics and write eval/reports/<dataset>-<pipeline>.md.

    uv run python -m eval.run --dataset invoices-synthetic --pipeline A
    uv run python -m eval.run --dataset claims-synthetic --pipeline A
    uv run python -m eval.run --dataset questions-synthetic --pipeline E-keyword
    ... --limit 10      only the first 10 items (quick check, the report says so)
    ... --save-db       also store an EvalRun row (shared, synthetic) for the Evaluations page

Pipelines B, C and D call paid models and stop with a message unless paid calls are switched on.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.evals.dataset import DATA_DIR, DATASETS
from app.evals.pipeline import PaidPipelineDisabled
from app.evals.question_eval import PipelineUnavailable
from app.evals.report import LABELS, fmt_metric
from app.evals.runner import run_eval, save_run

REPORTS_DIR = Path(__file__).with_name("reports")
PIPELINES = ("A", "B", "C", "D", "E-keyword", "E-hybrid", "E-hybrid-rerank")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a Folio pipeline on a SYNTHETIC dataset.")
    parser.add_argument("--dataset", choices=DATASETS, default="invoices-synthetic")
    parser.add_argument("--pipeline", choices=PIPELINES, default="A")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--save-db", action="store_true", help="store an EvalRun row in the configured database")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--quiet", action="store_true", help="no per-document progress lines")
    args = parser.parse_args()

    say = (lambda _m: None) if args.quiet else (lambda m: print(m, file=sys.stderr, flush=True))
    try:
        outcome = run_eval(args.dataset, args.pipeline, args.limit, data_dir=args.data_dir, progress=say)
    except (PaidPipelineDisabled, PipelineUnavailable, ValueError) as e:
        print(f"not run: {e}", file=sys.stderr)
        raise SystemExit(2) from e

    print(f"\n{args.dataset} / pipeline {args.pipeline} (SYNTHETIC), {outcome.documents} documents")
    for name, value in outcome.metrics.model_dump().items():
        if value is not None:
            print(f"  {LABELS[name]:<44} {fmt_metric(name, value)}")
    REPORTS_DIR.mkdir(exist_ok=True)
    suffix = f"-limit{args.limit}" if args.limit else ""
    path = REPORTS_DIR / f"{args.dataset}-{args.pipeline}{suffix}.md"
    path.write_text(outcome.report_md)
    print(f"report: {path}")
    if args.save_db:
        print(f"saved EvalRun {save_run(outcome, args.dataset, args.pipeline)}")


if __name__ == "__main__":
    main()

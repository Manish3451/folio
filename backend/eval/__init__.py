"""Folio evaluation: SYNTHETIC datasets with an answer key, and the command-line runners.

    python -m eval.generate --n 150 --seed 7   writes backend/data/eval/ (git ignores it)
    python -m eval.run --dataset invoices-synthetic --pipeline A   scores, prints, writes eval/reports/*.md

The scoring itself lives in app/evals (so the API's "Run evaluation" button can use it too).
"""

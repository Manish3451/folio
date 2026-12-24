"""Where the SYNTHETIC eval datasets live and how to load their answer keys.

    backend/data/eval/<dataset>/manifest.json      what the generator made (seed, counts, "today")
    backend/data/eval/<dataset>/answer_key.jsonl   one JSON object per document (or per claim packet)
    backend/data/eval/questions-synthetic/questions.jsonl

The data folder is not in git (it is ~100 MB of images and easy to remake). When it is missing we
build it with the default seed, so the API's "Run evaluation" button works on a fresh machine too.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_DIR

DATA_DIR = BACKEND_DIR / "data" / "eval"
DATASETS = ("invoices-synthetic", "claims-synthetic", "questions-synthetic")


def ensure_datasets(data_dir: Path = DATA_DIR) -> None:
    """Generate the datasets (seed 7, 150 invoices) if they are not on disk yet."""
    if all((data_dir / name / "manifest.json").exists() for name in DATASETS):
        return
    from eval.generate import generate  # the generator lives next to the CLI, outside the app package

    generate(data_dir)


def manifest(dataset: str, data_dir: Path = DATA_DIR) -> dict[str, Any]:
    return json.loads((data_dir / dataset / "manifest.json").read_text())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def answer_key(dataset: str, data_dir: Path = DATA_DIR) -> list[dict[str, Any]]:
    name = "questions.jsonl" if dataset == "questions-synthetic" else "answer_key.jsonl"
    return read_jsonl(data_dir / dataset / name)

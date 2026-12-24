"""run_eval on a tiny generated set: every dataset runs end to end, paid pipelines refuse, runs can be saved.

The full 150-invoice run is the CLI's job (minutes); here 3 invoices + 5 letters + 1 locked PDF are enough
to prove the wiring. Tests that need DA's or RV's code skip until those modules exist.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.config import Settings
from app.evals.runner import PaidPipelineDisabled, run_eval, save_run
from eval.generate import generate


@pytest.fixture(scope="module")
def tiny(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("eval-run")
    generate(out, n=3, seed=5, claims=1)
    return out


def _free(**extra: object) -> Settings:
    return Settings(llm_provider="off", vlm_provider="off", llm_api_key="", llm_max_cost_usd=0, **extra)


@pytest.mark.parametrize("pipeline", ["B", "C", "D"])
def test_paid_pipelines_refuse_without_paid_settings(tiny: Path, pipeline: str) -> None:
    with pytest.raises(PaidPipelineDisabled):
        run_eval("invoices-synthetic", pipeline, data_dir=tiny, settings=_free())


def test_pipeline_must_fit_the_dataset(tiny: Path) -> None:
    with pytest.raises(ValueError):
        run_eval("questions-synthetic", "A", data_dir=tiny, settings=_free())


def _needs_docai() -> None:
    pytest.importorskip("app.docai.extract")
    pytest.importorskip("app.docai.classify")
    pytest.importorskip("app.providers.factory")


def test_invoices_tiny_run(tiny: Path) -> None:
    _needs_docai()
    out = run_eval("invoices-synthetic", "A", data_dir=tiny, settings=_free())
    m = out.metrics
    assert out.documents == 9
    for value in (m.field_accuracy, m.exact_match, m.json_validity, m.review_rate, m.table_accuracy):
        assert value is not None and 0 <= value <= 1
    assert m.cost_per_doc_usd == 0
    assert m.latency_p50_s is not None and m.latency_p50_s > 0
    assert "SYNTHETIC" in out.report_md and "## By rendition" in out.report_md
    assert "line_items" in out.per_field


def test_claims_tiny_run(tiny: Path) -> None:
    _needs_docai()
    out = run_eval("claims-synthetic", "A", data_dir=tiny, settings=_free())
    assert out.documents >= 4
    assert out.metrics.field_accuracy is not None
    assert "## Case checks per packet" in out.report_md


@pytest.mark.db
def test_questions_keyword_run_cleans_up(tiny: Path, db_url: str) -> None:
    _needs_docai()
    from sqlalchemy import text

    from app.db.session import get_engine

    out = run_eval("questions-synthetic", "E-keyword", limit=5, data_dir=tiny, settings=_free(database_url=db_url))
    assert out.documents == 5
    assert out.metrics.recall_at_10 is not None and out.metrics.recall_at_1 <= out.metrics.recall_at_10
    with get_engine(db_url).connect() as conn:  # the temporary org and its chunks are gone
        assert conn.execute(text("select count(*) from orgs where name like 'Folio eval, temporary%'")).scalar() == 0


@pytest.mark.db
def test_save_run_stores_a_shared_synthetic_row(clean_db: str) -> None:
    from app.db.models import EvalRun
    from app.db.session import system_session
    from app.evals.runner import EvalOutcome
    from app.schemas.api import EvalMetrics

    outcome = EvalOutcome(EvalMetrics(field_accuracy=0.5), {"total": 0.5}, 3, "# report")
    run_id = save_run(outcome, "invoices-synthetic", "A", _free(database_url=clean_db))
    with system_session(clean_db) as s:
        row = s.get(EvalRun, run_id)
        assert row is not None and row.org_id is None and row.synthetic and row.status == "done"
        assert row.metrics["field_accuracy"] == 0.5 and row.documents == 3
    assert isinstance(run_id, uuid.UUID)

"""What one run of the pipeline carries from stage to stage.

A "run" is one processing of a document (the upload, or a reprocess). Its id is in the job payload, so
when the worker crashes and the job is retried, every stage can ask "did I already finish in THIS run?"
and skip itself instead of reading pages or calling a model a second time.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from app.domain.checks import CheckResult
from app.domain.extraction import Classification, ExtractionResult
from app.domain.parsed import ParsedDoc
from app.domain.schema import DocSchema
from app.ports import CostMeter
from app.services.platform import Platform


class PermanentFailure(Exception):
    """Retrying cannot help (password-protected or corrupt file). The document fails at once."""


@dataclass
class RunState:
    platform: Platform
    org_id: uuid.UUID
    document_id: uuid.UUID
    run: str  # run id from the job payload
    pipeline: str  # rules | rules+llm | vlm+llm | router
    reread: bool  # read the pages again even if they are saved (a new reader was asked for)
    org_settings: dict[str, Any]
    meter: CostMeter
    # filled by the stages (or restored from rows when a stage is skipped)
    parsed: ParsedDoc | None = None
    classification: Classification | None = None
    schema: DocSchema | None = None
    extraction_id: uuid.UUID | None = None
    extraction: ExtractionResult | None = None
    checks: list[CheckResult] = field(default_factory=list)
    jobs_to_notify: list[uuid.UUID] = field(default_factory=list)  # webhook jobs, woken after commit

    @property
    def uses_llm(self) -> bool:
        return self.pipeline != "rules"


@dataclass
class StageOutcome:
    message: str  # the sentence shown in the timeline
    data: dict[str, Any] = field(default_factory=dict)

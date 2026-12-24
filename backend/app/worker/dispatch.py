"""Telling a worker "there is a new job". The jobs table stays the source of truth: a lost wake-up only
means the job waits for the next poll or cron sweep.

    WORKER_MODE=inline  InlineDispatcher  ─▶ sets a threading.Event the in-process worker thread waits on
    WORKER_MODE=modal   ModalDispatcher   ─▶ modal.Function.from_name("folio", "process_job").spawn(job_id)
    WORKER_MODE=off     NullDispatcher    ─▶ nothing (run `python -m app.cli worker` yourself)
"""

from __future__ import annotations

import logging
import threading
import uuid

from app.core.config import Settings
from app.ports import JobDispatcher
from app.services.platform import NullDispatcher

log = logging.getLogger(__name__)


class InlineDispatcher:
    def __init__(self) -> None:
        self.wake = threading.Event()

    def notify(self, job_id: uuid.UUID) -> None:
        self.wake.set()


class ModalDispatcher:
    """Spawns the deployed Modal function. `modal` is imported here only: it is not a project dependency."""

    def notify(self, job_id: uuid.UUID) -> None:
        try:
            import modal  # type: ignore[import-not-found]

            modal.Function.from_name("folio", "process_job").spawn(str(job_id))
        except Exception as e:  # never fail the upload: the cron sweep will pick the job up
            log.warning("could not spawn Modal worker for job %s: %s", job_id, e)


def make_dispatcher(settings: Settings) -> JobDispatcher:
    if settings.worker_mode == "inline":
        return InlineDispatcher()
    if settings.worker_mode == "modal":
        return ModalDispatcher()
    return NullDispatcher()

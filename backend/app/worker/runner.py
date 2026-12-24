"""The worker: claim a job, run it, record the outcome. Same code inline (a thread in the API) and on Modal.

process_job(job_id)  run that one job if it is due (safe to call twice: the second call finds it taken)
sweep(limit)         run every due or stuck job, up to `limit`; returns how many ran
run_forever()        sweep, then sleep until woken (new job) or WORKER_POLL_SECONDS pass

claim (system tx, commit) ─▶ work (org txs) ─▶ ok ─▶ job done
                                          └─ error ─▶ retry later (backoff) ─▶ … ─▶ failed + document failed
"""

from __future__ import annotations

import logging
import threading
import traceback
import uuid
from functools import lru_cache

from app.core.config import get_settings
from app.db.session import org_session, system_session
from app.pipeline.context import PermanentFailure
from app.pipeline.runner import fail_document, run_document
from app.services import evals, webhooks
from app.services.platform import Platform
from app.storage import default_storage
from app.worker.dispatch import InlineDispatcher, make_dispatcher
from app.worker.queue import ClaimedJob, claim, complete, retry_or_fail

log = logging.getLogger(__name__)


@lru_cache
def default_platform() -> Platform:
    """The worker's own Platform when nobody passes one (Modal function, CLI)."""
    settings = get_settings()
    return Platform(settings=settings, storage=default_storage(), dispatcher=make_dispatcher(settings))


def _readable(e: Exception) -> str:
    text = str(e).strip()
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


def _work(platform: Platform, job: ClaimedJob, final: bool) -> None:
    if job.kind == "process":
        if job.document_id is None:
            raise PermanentFailure("process job without a document")
        run_document(platform, job.org_id, job.document_id, job.payload)
    elif job.kind == "webhook":
        with org_session(job.org_id) as s:
            retry = webhooks.deliver(s, platform, job.org_id, uuid.UUID(str(job.payload["delivery_id"])), final)
        if retry:
            raise webhooks.DeliveryFailed(retry)
    elif job.kind == "eval":
        with org_session(job.org_id) as s:
            evals.run_job(s, job.org_id, job.payload)
    else:
        raise PermanentFailure(f"unknown job kind {job.kind!r}")


def execute(platform: Platform, job: ClaimedJob) -> None:
    max_attempts = platform.settings.job_max_attempts
    final = job.attempts >= max_attempts
    error: str | None = None
    permanent = False
    if job.attempts > max_attempts:
        # Reclaimed after a worker died on every attempt: do not loop forever.
        error, permanent = f"the worker stopped during processing {job.attempts - 1} times", True
    else:
        try:
            _work(platform, job, final)
        except PermanentFailure as e:
            error, permanent = str(e), True
        except webhooks.DeliveryFailed as e:  # expected when a receiver is down: no traceback needed
            log.info("webhook job %s attempt %s: %s", job.id, job.attempts, e)
            error = str(e)
        except Exception as e:  # any other error is retried; the job row keeps the reason
            log.warning("job %s (%s) attempt %s failed:\n%s", job.id, job.kind, job.attempts, traceback.format_exc())
            error = _readable(e)
    with system_session() as s:
        if error is None:
            complete(s, job.id)
            return
        failed = retry_or_fail(s, job.id, error, max_attempts, permanent=permanent)
    if failed and job.kind == "process" and job.document_id is not None:
        message = error if permanent else f"processing failed after {job.attempts} attempts: {error}"
        fail_document(platform, job.org_id, job.document_id, message)


def process_job(job_id: uuid.UUID, platform: Platform | None = None) -> None:
    """Claim and run one job. Does nothing if it is not due, already running, or finished."""
    platform = platform or default_platform()
    with system_session() as s:
        job = claim(s, job_id)
    if job is not None:
        execute(platform, job)


def sweep(limit: int = 20, platform: Platform | None = None) -> int:
    """Run due and stuck jobs, oldest first. The Modal cron and the inline loop both call this."""
    platform = platform or default_platform()
    ran = 0
    while ran < limit:
        with system_session() as s:
            job = claim(s)
        if job is None:
            break
        execute(platform, job)
        ran += 1
    return ran


def run_forever(platform: Platform | None = None, stop: threading.Event | None = None) -> None:
    """The inline worker loop. Wakes early when the API's InlineDispatcher is notified."""
    platform = platform or default_platform()
    stop = stop or threading.Event()
    wake = platform.dispatcher.wake if isinstance(platform.dispatcher, InlineDispatcher) else threading.Event()
    while not stop.is_set():
        try:
            ran = sweep(platform=platform)
        except Exception:  # e.g. the database restarted: log, wait, try again
            log.exception("worker sweep failed")
            ran = 0
        if ran == 0:
            wake.wait(platform.settings.worker_poll_seconds)
            wake.clear()


def start_inline(platform: Platform) -> tuple[threading.Thread, threading.Event]:
    """Start run_forever in a daemon thread (WORKER_MODE=inline). Returns the thread and its stop flag."""
    stop = threading.Event()
    thread = threading.Thread(target=run_forever, args=(platform, stop), name="folio-worker", daemon=True)
    thread.start()
    return thread, stop

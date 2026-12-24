"""The long-lived things a service may need, built once per process (API app or worker) and passed down.

    Platform(settings, storage, dispatcher, webhook_transport)
       ▲ create_app() builds one for the API      ▲ the worker builds one for itself

Passing it explicitly (instead of importing globals) is what lets a test swap storage for a temp
folder, or the webhook HTTP client for httpx.MockTransport, without patching anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from app.core.config import Settings
from app.ports import JobDispatcher, StoragePort


class NullDispatcher:
    """Used when WORKER_MODE=off: jobs wait in the table until someone runs the worker or the sweep."""

    def notify(self, job_id: object) -> None:
        return None


@dataclass
class Platform:
    settings: Settings
    storage: StoragePort
    dispatcher: JobDispatcher = field(default_factory=NullDispatcher)
    webhook_transport: httpx.BaseTransport | None = None  # None = real network

    def http_client(self) -> httpx.Client:
        return httpx.Client(transport=self.webhook_transport, timeout=10, follow_redirects=False)

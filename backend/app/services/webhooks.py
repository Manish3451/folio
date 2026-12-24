"""Webhooks: tell another system when a document is done (or needs review), signed so it can trust us.

Signing (same idea as Stripe):
    t    = unix time now
    sig  = hex( HMAC_SHA256(secret, f"{t}.{body}") )
    header  X-Folio-Signature: t=<t>,v1=<sig>
The receiver recomputes sig with its copy of the secret. A match proves the body came from us and was
not changed; checking that t is recent stops someone replaying an old delivery.

Delivery is a job (kind="webhook"), so a receiver that is down gets retries with backoff from the worker:

    finalize ─▶ WebhookDelivery(pending) + Job(webhook) ─▶ worker: POST ─▶ 2xx ─▶ ok
                                                                       └─ else ─▶ retry later ─▶ failed after max
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.db.models import Document, Webhook, WebhookDelivery
from app.repositories.operations import JobRepository, WebhookRepository
from app.schemas import api
from app.services import events
from app.services.errors import NotFound
from app.services.platform import Platform
from app.services.views import delivery_out, webhook_out

SIGNATURE_HEADER = "X-Folio-Signature"


class DeliveryFailed(Exception):
    """The receiver did not answer 2xx. The worker retries the job later."""


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    t = int(time.time()) if timestamp is None else timestamp
    mac = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}"


def verify_signature(secret: str, body: bytes, header: str, tolerance_s: int = 300) -> bool:
    """What a receiver does (also used by our tests)."""
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        t = int(parts["t"])
    except (KeyError, ValueError):
        return False
    if abs(time.time() - t) > tolerance_s:
        return False
    expected = sign(secret, body, t).split("v1=", 1)[1]
    return hmac.compare_digest(expected, parts.get("v1", ""))


def body_bytes(event: str, delivery_id: uuid.UUID, payload: dict[str, Any]) -> bytes:
    envelope = {"id": str(delivery_id), "event": event, "data": payload}
    return json.dumps(envelope, separators=(",", ":"), sort_keys=True, default=str).encode()


# ---------------- CRUD ----------------


def list_webhooks(session: Session, ctx: OrgContext) -> list[api.WebhookOut]:
    repo = WebhookRepository(session, ctx.org_id)
    return [webhook_out(repo, h) for h in repo.list()]


def create_webhook(session: Session, ctx: OrgContext, body: api.WebhookCreate) -> api.WebhookCreated:
    hook = Webhook(
        org_id=ctx.org_id,
        url=str(body.url),
        secret="whsec_" + secrets.token_urlsafe(24),
        events=sorted(set(body.events)),
        enabled=True,
    )
    session.add(hook)
    session.flush()
    session.refresh(hook)
    events.record(session, ctx.org_id, "webhook.created", f"webhook added for {hook.url}", actor_id=ctx.user_id)
    out = webhook_out(WebhookRepository(session, ctx.org_id), hook)
    return api.WebhookCreated(**out.model_dump(), secret=hook.secret)


def _get(session: Session, ctx: OrgContext, webhook_id: uuid.UUID) -> Webhook:
    hook = WebhookRepository(session, ctx.org_id).get(webhook_id)
    if hook is None:
        raise NotFound("webhook not found")
    return hook


def update_webhook(session: Session, ctx: OrgContext, webhook_id: uuid.UUID, body: api.WebhookUpdate) -> api.WebhookOut:
    hook = _get(session, ctx, webhook_id)
    if body.events is not None:
        hook.events = sorted(set(body.events))
    if body.enabled is not None:
        hook.enabled = body.enabled
    session.flush()
    return webhook_out(WebhookRepository(session, ctx.org_id), hook)


def delete_webhook(session: Session, ctx: OrgContext, webhook_id: uuid.UUID) -> None:
    session.delete(_get(session, ctx, webhook_id))
    session.flush()


def list_deliveries(session: Session, ctx: OrgContext, webhook_id: uuid.UUID) -> list[api.WebhookDeliveryOut]:
    _get(session, ctx, webhook_id)
    return [delivery_out(d) for d in WebhookRepository(session, ctx.org_id).deliveries(webhook_id)]


# ---------------- sending ----------------


def enqueue(session: Session, org_id: uuid.UUID, event: str, payload: dict[str, Any]) -> list[uuid.UUID]:
    """One pending delivery + one webhook job per subscribed endpoint. Returns job ids to notify after commit."""
    jobs = JobRepository(session, org_id)
    job_ids = []
    for hook in WebhookRepository(session, org_id).subscribed(event):
        delivery = WebhookDelivery(org_id=org_id, webhook_id=hook.id, event=event, payload=payload, status="pending")
        session.add(delivery)
        session.flush()
        job_ids.append(jobs.add("webhook", payload={"delivery_id": str(delivery.id)}).id)
    return job_ids


def attempt(session: Session, platform: Platform, delivery: WebhookDelivery, hook: Webhook) -> bool:
    """POST once. Records the attempt on the delivery row; True when the receiver answered 2xx."""
    body = body_bytes(delivery.event, delivery.id, delivery.payload)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Folio-Webhooks/1",
        SIGNATURE_HEADER: sign(hook.secret, body),
        "X-Folio-Event": delivery.event,
        "X-Folio-Delivery": str(delivery.id),
    }
    delivery.attempts += 1
    try:
        with platform.http_client() as client:
            response = client.post(hook.url, content=body, headers=headers)
        delivery.response_code = response.status_code
        ok = 200 <= response.status_code < 300
        delivery.error = None if ok else f"receiver answered HTTP {response.status_code}"
    except httpx.HTTPError as e:
        ok = False
        delivery.response_code = None
        delivery.error = f"could not reach receiver: {type(e).__name__}"
    if ok:
        delivery.status = "ok"
        delivery.delivered_at = datetime.now(UTC)
    session.flush()
    return ok


def deliver(session: Session, platform: Platform, org_id: uuid.UUID, delivery_id: uuid.UUID, final: bool) -> str | None:
    """The webhook job body. Returns None when finished (sent, or given up), else the error to retry on.

    It returns instead of raising so the attempt (count, response code) is saved when the session commits;
    the worker raises DeliveryFailed afterwards to schedule the retry.
    """
    repo = WebhookRepository(session, org_id)
    delivery = repo.delivery(delivery_id)
    if delivery is None or delivery.status == "ok":
        return None
    hook = repo.get(delivery.webhook_id)
    if hook is None or not hook.enabled:
        delivery.status = "failed"
        delivery.error = "webhook was removed or switched off"
        return None
    if attempt(session, platform, delivery, hook):
        return None
    if final:
        delivery.status = "failed"
        return None
    return delivery.error or "delivery failed"


def send_test(session: Session, ctx: OrgContext, platform: Platform, webhook_id: uuid.UUID) -> api.WebhookDeliveryOut:
    """A signed "test" delivery sent right now (one attempt), so an admin can check their receiver."""
    hook = _get(session, ctx, webhook_id)
    delivery = WebhookDelivery(
        org_id=ctx.org_id,
        webhook_id=hook.id,
        event="test",
        payload={"message": "Test delivery from Folio", "webhook_id": str(hook.id)},
        status="pending",
    )
    session.add(delivery)
    session.flush()
    if not attempt(session, platform, delivery, hook):
        delivery.status = "failed"
    session.flush()
    session.refresh(delivery)
    return delivery_out(delivery)


def document_payload(doc: Document) -> dict[str, Any]:
    return {
        "document_id": str(doc.id),
        "filename": doc.filename,
        "status": doc.status,
        "doc_type": doc.doc_type,
        "review_reasons": list(doc.review_reasons or []),
        "case_id": str(doc.case_id) if doc.case_id else None,
        "error": doc.error,
    }

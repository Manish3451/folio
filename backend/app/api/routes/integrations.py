"""API keys and webhooks (admins only)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import Admin, OrgDB, get_platform
from app.schemas import api
from app.services import api_keys, webhooks
from app.services.platform import Platform

router = APIRouter(tags=["integrations"])


@router.get("/api-keys", response_model=list[api.ApiKeyOut])
def list_keys(ctx: Admin, db: OrgDB) -> list[api.ApiKeyOut]:
    return api_keys.list_keys(db, ctx)


@router.post("/api-keys", response_model=api.ApiKeyCreated, status_code=201)
def create_key(body: api.ApiKeyCreate, ctx: Admin, db: OrgDB) -> api.ApiKeyCreated:
    """The key is in this answer once. Only its hash is stored."""
    return api_keys.create_key(db, ctx, body)


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: uuid.UUID, ctx: Admin, db: OrgDB) -> Response:
    api_keys.revoke_key(db, ctx, key_id)
    return Response(status_code=204)


@router.get("/webhooks", response_model=list[api.WebhookOut])
def list_webhooks(ctx: Admin, db: OrgDB) -> list[api.WebhookOut]:
    return webhooks.list_webhooks(db, ctx)


@router.post("/webhooks", response_model=api.WebhookCreated, status_code=201)
def create_webhook(body: api.WebhookCreate, ctx: Admin, db: OrgDB) -> api.WebhookCreated:
    return webhooks.create_webhook(db, ctx, body)


@router.patch("/webhooks/{webhook_id}", response_model=api.WebhookOut)
def update_webhook(webhook_id: uuid.UUID, body: api.WebhookUpdate, ctx: Admin, db: OrgDB) -> api.WebhookOut:
    return webhooks.update_webhook(db, ctx, webhook_id, body)


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: uuid.UUID, ctx: Admin, db: OrgDB) -> Response:
    webhooks.delete_webhook(db, ctx, webhook_id)
    return Response(status_code=204)


@router.get("/webhooks/{webhook_id}/deliveries", response_model=list[api.WebhookDeliveryOut])
def deliveries(webhook_id: uuid.UUID, ctx: Admin, db: OrgDB) -> list[api.WebhookDeliveryOut]:
    return webhooks.list_deliveries(db, ctx, webhook_id)


@router.post("/webhooks/{webhook_id}/test", response_model=api.WebhookDeliveryOut)
def test_webhook(
    webhook_id: uuid.UUID, ctx: Admin, db: OrgDB, platform: Annotated[Platform, Depends(get_platform)]
) -> api.WebhookDeliveryOut:
    """Send one signed test delivery now and show what the receiver answered."""
    return webhooks.send_test(db, ctx, platform, webhook_id)

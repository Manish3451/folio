"""API keys: create (shown once), list, revoke, and check one on a request."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.auth.api_keys import hash_key, new_key
from app.db.models import ApiKey
from app.repositories.accounts import AccountsDirectory, MembersRepository, users_by_id
from app.schemas import api
from app.services import events
from app.services.errors import NotFound
from app.services.views import api_key_out


def list_keys(session: Session, ctx: OrgContext) -> list[api.ApiKeyOut]:
    keys = MembersRepository(session, ctx.org_id).api_keys()
    users = users_by_id(session, {k.created_by for k in keys if k.created_by})
    return [api_key_out(k, users.get(k.created_by) if k.created_by else None) for k in keys]


def create_key(session: Session, ctx: OrgContext, body: api.ApiKeyCreate) -> api.ApiKeyCreated:
    key, digest = new_key()
    row = ApiKey(
        org_id=ctx.org_id,
        name=body.name.strip(),
        prefix=key[: len("fol_live_")],
        last4=key[-4:],
        key_hash=digest,
        role=body.role,
        created_by=ctx.user_id,
    )
    session.add(row)
    session.flush()
    session.refresh(row)
    events.record(session, ctx.org_id, "api_key.created", f"API key {row.name} ({body.role})", actor_id=ctx.user_id)
    creator = users_by_id(session, {ctx.user_id}).get(ctx.user_id) if ctx.user_id else None
    return api.ApiKeyCreated(**api_key_out(row, creator).model_dump(), key=key)


def revoke_key(session: Session, ctx: OrgContext, key_id: uuid.UUID) -> None:
    row = MembersRepository(session, ctx.org_id).api_key(key_id)
    if row is None:
        raise NotFound("API key not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        events.record(session, ctx.org_id, "api_key.revoked", f"API key {row.name} revoked", actor_id=ctx.user_id)
    session.flush()


def authenticate_key(session: Session, raw: str) -> ApiKey | None:
    """SYSTEM session: the key tells us the org. Marks it used, so admins can spot keys nobody uses."""
    row = AccountsDirectory(session).api_key_by_hash(hash_key(raw))
    if row is not None:
        row.last_used_at = datetime.now(UTC)
        session.flush()
    return row

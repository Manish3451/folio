"""FastAPI dependencies: settings, who is calling, which org, which role, and the org-locked DB session.

    request ─▶ get_principal ─▶ get_org_context ─▶ require_role("admin") ─▶ org_db ─▶ route ─▶ service
               (token/key)      (X-Org-Id or        (403 if too low)       (RLS session
                                 first membership)                           for that org)

Every org route gets its session from `org_db`, so it is impossible to write a route that forgets the
org lock. The session commits when the route returns without error (scope="function": BEFORE the
response is sent, so a client never sees a 2xx for something that was not saved).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.auth import ROLE_RANK, AuthError, OrgContext, Principal
from app.auth.api_keys import is_api_key
from app.core.config import Settings
from app.db.session import org_session, system_session
from app.ports import AuthPort, Identity
from app.repositories.accounts import AccountsDirectory, EmailTaken
from app.repositories.base import keep_org_scope
from app.services import api_keys as key_service
from app.services.errors import Conflict, Forbidden
from app.services.platform import Platform


def get_platform(request: Request) -> Platform:
    return request.app.state.platform


def get_settings(request: Request) -> Settings:
    return request.app.state.platform.settings


def get_auth(request: Request) -> AuthPort:
    return request.app.state.auth


def _bearer(authorization: str | None) -> str:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    return ""


def get_principal(
    settings: Annotated[Settings, Depends(get_settings)],
    auth: Annotated[AuthPort, Depends(get_auth)],
    authorization: Annotated[str | None, Header()] = None,
    x_dev_user: Annotated[str | None, Header()] = None,
) -> Principal:
    """Check the credential and make sure the person has a users row (and their invitations are accepted)."""
    token = _bearer(authorization)
    if token and is_api_key(token):
        with system_session() as s:
            key = key_service.authenticate_key(s, token)
            if key is None:
                raise AuthError("invalid or revoked API key")
            return Principal(api_key_id=key.id, key_org_id=key.org_id, key_role=key.role)
    if settings.auth_mode == "dev":
        token = (x_dev_user or "").strip()
    if not token:
        raise AuthError("sign in required")
    identity: Identity = auth.authenticate(token)
    with system_session() as s:
        directory = AccountsDirectory(s)
        try:
            user = directory.upsert_user(identity)
        except EmailTaken as e:
            raise Conflict(f"{e} is already linked to another account") from e
        directory.accept_invitations(user)
    return Principal(identity=identity)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def get_org_context(principal: CurrentPrincipal, x_org_id: Annotated[str | None, Header()] = None) -> OrgContext:
    """The org this request runs in. API keys are bound to one org; people pick one with X-Org-Id."""
    if principal.api_key_id is not None:
        assert principal.key_org_id is not None and principal.key_role is not None
        if x_org_id and x_org_id != str(principal.key_org_id):
            raise Forbidden("this API key belongs to another organisation")
        return OrgContext(principal.key_org_id, principal.key_role, None, principal.api_key_id)
    assert principal.user_id is not None
    with system_session() as s:
        memberships = AccountsDirectory(s).memberships(principal.user_id)
    if not memberships:
        raise Forbidden("you are not a member of any organisation yet: create one or ask for an invitation")
    if x_org_id:
        try:
            wanted = uuid.UUID(x_org_id)
        except ValueError as e:
            raise Forbidden("X-Org-Id is not a valid id") from e
        match = next((m for m, _ in memberships if m.org_id == wanted), None)
        if match is None:
            raise Forbidden("you are not a member of that organisation")
        return OrgContext(match.org_id, match.role, principal.user_id)
    first, _ = memberships[0]
    return OrgContext(first.org_id, first.role, principal.user_id)


CurrentOrg = Annotated[OrgContext, Depends(get_org_context)]


def require_role(role: str) -> Callable[[OrgContext], OrgContext]:
    """Dependency factory: `Depends(require_role("admin"))` refuses callers below admin with 403."""
    if role not in ROLE_RANK:
        raise ValueError(role)

    def guard(ctx: CurrentOrg) -> OrgContext:
        if not ctx.at_least(role):
            raise Forbidden(f"this needs the {role} role (you are {ctx.role})")
        return ctx

    return guard


Viewer = Annotated[OrgContext, Depends(require_role("viewer"))]
Reviewer = Annotated[OrgContext, Depends(require_role("reviewer"))]
Admin = Annotated[OrgContext, Depends(require_role("admin"))]
Owner = Annotated[OrgContext, Depends(require_role("owner"))]


def org_db(ctx: CurrentOrg) -> Iterator[Session]:
    """An RLS-locked session for the request's org, kept locked even after a mid-request commit."""
    with org_session(ctx.org_id) as session:
        keep_org_scope(session, ctx.org_id)
        yield session


OrgDB = Annotated[Session, Depends(org_db, scope="function")]

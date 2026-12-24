"""Me, orgs, members, invitations, usage, providers."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from app.api.deps import Admin, CurrentPrincipal, OrgDB, Owner, Viewer, get_settings
from app.auth import AuthError
from app.core.config import Settings
from app.db.session import system_session
from app.repositories.accounts import AccountsDirectory, MembersRepository, users_by_id
from app.schemas import api
from app.services import orgs, providers
from app.services.views import org_out, user_out

router = APIRouter(tags=["orgs"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/me", response_model=api.Me)
def me(principal: CurrentPrincipal, x_org_id: Annotated[str | None, Header()] = None) -> api.Me:
    """Works with zero memberships, so the frontend can send a new person to onboarding."""
    if principal.user_id is None:
        raise AuthError("API keys have no user; /v1/me is for people", status_code=403)
    with system_session() as s:
        directory = AccountsDirectory(s)
        user = users_by_id(s, {principal.user_id})[principal.user_id]
        rows = directory.memberships(principal.user_id)
        memberships = [api.MembershipOut(org=org_out(o), role=m.role) for m, o in rows]  # type: ignore[arg-type]
        current = next((m for m, _ in rows if x_org_id and str(m.org_id) == x_org_id), rows[0][0] if rows else None)
        return api.Me(
            user=user_out(user),  # type: ignore[arg-type]
            memberships=memberships,
            current_org_id=current.org_id if current else None,
            role=current.role if current else None,  # type: ignore[arg-type]
        )


@router.post("/orgs", response_model=api.OrgOut, status_code=201)
def create_org(body: api.OrgCreate, principal: CurrentPrincipal, settings: SettingsDep) -> api.OrgOut:
    if principal.identity is None:
        raise AuthError("API keys cannot create organisations", status_code=403)
    with system_session() as s:
        return org_out(orgs.create_org(s, settings, principal.identity, body))


@router.get("/org", response_model=api.OrgOut)
def get_org(ctx: Viewer, db: OrgDB) -> api.OrgOut:
    return org_out(MembersRepository(db, ctx.org_id).org())


@router.patch("/org", response_model=api.OrgOut)
def update_org(body: api.OrgUpdate, ctx: Owner, db: OrgDB) -> api.OrgOut:
    return orgs.update_org(db, ctx, body)


@router.get("/org/members", response_model=list[api.MemberOut])
def members(ctx: Viewer, db: OrgDB) -> list[api.MemberOut]:
    return orgs.list_members(db, ctx)


@router.post("/org/invitations", response_model=api.MemberOut, status_code=201)
def invite(body: api.InvitationCreate, ctx: Admin, db: OrgDB) -> api.MemberOut:
    return orgs.invite(db, ctx, body)


@router.delete("/org/invitations/{invitation_id}", status_code=204)
def cancel_invitation(invitation_id: uuid.UUID, ctx: Admin, db: OrgDB) -> Response:
    orgs.cancel_invitation(db, ctx, invitation_id)
    return Response(status_code=204)


@router.patch("/org/members/{user_id}", response_model=api.MemberOut)
def update_member(user_id: uuid.UUID, body: api.MemberUpdate, ctx: Admin, db: OrgDB) -> api.MemberOut:
    return orgs.update_member(db, ctx, user_id, body)


@router.delete("/org/members/{user_id}", status_code=204)
def remove_member(user_id: uuid.UUID, ctx: Admin, db: OrgDB) -> Response:
    orgs.remove_member(db, ctx, user_id)
    return Response(status_code=204)


@router.get("/org/usage", response_model=api.UsageOut)
def usage(ctx: Viewer, db: OrgDB, month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None) -> api.UsageOut:
    return orgs.usage(db, ctx, month)


@router.get("/org/providers", response_model=list[api.ProviderStatus])
def list_providers(ctx: Viewer, db: OrgDB, settings: SettingsDep) -> list[api.ProviderStatus]:
    return providers.list_providers(db, ctx, settings)


@router.patch("/org/providers", response_model=list[api.ProviderStatus])
def update_providers(
    body: api.ProvidersUpdate, ctx: Admin, db: OrgDB, settings: SettingsDep
) -> list[api.ProviderStatus]:
    return providers.update_providers(db, ctx, settings, body)

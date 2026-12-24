"""Orgs, members, invitations, usage and provider switches.

Creating an org seeds it from a template, so a new team can upload an invoice in the first minute:

    POST /v1/orgs {template: "insurance_claim"}
      ├─ org row + caller as owner
      ├─ one schema per type in TEMPLATE_SETS["insurance_claim"]  (claim_form, policy, medical_report, invoice)
      └─ default_rules(type) for each, plus default_rules("case") for the cross-document checks
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import OrgContext, allowed_emails
from app.core.config import Settings
from app.db.models import Invitation, Membership, Org, Rule, SchemaRow
from app.docai.schema_tools import to_json_schema
from app.docai.templates import TEMPLATE_SETS, TEMPLATES
from app.domain.schema import DocSchema
from app.ports import Identity
from app.repositories.accounts import AccountsDirectory, MembersRepository
from app.repositories.operations import UsageRepository
from app.schemas import api
from app.services import events
from app.services.errors import BadRequest, Conflict, Forbidden, NotFound
from app.services.views import org_out
from app.verify.catalog import default_rules

DEFAULT_ORG_SETTINGS: dict[str, Any] = {
    "llm_enabled": False,
    "vlm_enabled": False,
    "embeddings_enabled": True,
    "rerank_enabled": False,
    "page_quota": 10000,
    "spend_cap_usd": 0.0,
}
# Templates whose documents are grouped into cases get the cross-document rules too.
CASE_TEMPLATES = ("insurance_claim",)


def _schema_row(org_id: uuid.UUID | None, schema: DocSchema, *, template: bool, by: uuid.UUID | None) -> SchemaRow:
    return SchemaRow(
        org_id=org_id,
        doc_type=schema.doc_type,
        version=schema.version,
        title=schema.title,
        definition=schema.model_dump(mode="json"),
        json_schema=to_json_schema(schema),
        is_active=True,
        is_template=template,
        created_by=by,
    )


def ensure_shared_templates(session: Session) -> None:
    """Built-in templates as shared rows (org_id NULL) so GET /v1/schemas can offer them. Needs a system session."""
    have = {
        (t, v)
        for t, v in session.execute(
            select(SchemaRow.doc_type, SchemaRow.version).where(SchemaRow.org_id.is_(None))
        ).all()
    }
    for schema in TEMPLATES.values():
        if (schema.doc_type, schema.version) not in have:
            session.add(_schema_row(None, schema, template=True, by=None))
    session.flush()


def seed_rules(session: Session, org_id: uuid.UUID, doc_type: str) -> None:
    for rule in default_rules(doc_type):
        session.add(
            Rule(
                org_id=org_id,
                doc_type=rule.doc_type,
                name=rule.name,
                kind=rule.kind,
                check=rule.check,
                params=rule.params,
                blocking=rule.blocking,
                enabled=rule.enabled,
                description=rule.description,
            )
        )
    session.flush()


def create_org(session: Session, settings: Settings, identity: Identity, body: api.OrgCreate) -> Org:
    """Runs in a SYSTEM session: the org does not exist yet, so there is no org for RLS to check against."""
    allow = allowed_emails(settings)
    if allow and identity.email.lower() not in allow:
        raise Forbidden("this account may not create an organisation (ask an admin to invite you)")
    directory = AccountsDirectory(session)
    org = directory.create_org(body.name.strip(), body.region, dict(DEFAULT_ORG_SETTINGS), identity.user_id)
    ensure_shared_templates(session)
    for doc_type in TEMPLATE_SETS[body.template]:
        session.add(_schema_row(org.id, TEMPLATES[doc_type], template=False, by=identity.user_id))
        seed_rules(session, org.id, doc_type)
    if body.template in CASE_TEMPLATES:
        seed_rules(session, org.id, "case")
    events.record(
        session,
        org.id,
        "org.created",
        f"organisation created from the {body.template.replace('_', ' ')} template",
        actor_id=identity.user_id,
        data={"template": body.template},
    )
    return org


def update_org(session: Session, ctx: OrgContext, body: api.OrgUpdate) -> api.OrgOut:
    org = MembersRepository(session, ctx.org_id).org()
    if body.name is not None:
        org.name = body.name.strip()
    session.flush()
    return org_out(org)


# ---------------- members ----------------


def list_members(session: Session, ctx: OrgContext) -> list[api.MemberOut]:
    repo = MembersRepository(session, ctx.org_id)
    out = [
        api.MemberOut(
            user_id=m.user_id,
            email=m.user.email,
            name=m.user.name,
            role=m.role,  # type: ignore[arg-type]
            status="active",
            created_at=m.created_at,
        )
        for m in repo.members()
    ]
    out += [_invite_out(i) for i in repo.pending_invitations()]
    return out


def _invite_out(i: Invitation) -> api.MemberOut:
    return api.MemberOut(
        user_id=None,
        invitation_id=i.id,
        email=i.email,
        name="",
        role=i.role,  # type: ignore[arg-type]
        status="invited",
        created_at=i.created_at,
    )


def _guard_role_change(ctx: OrgContext, target_role: str, new_role: str | None) -> None:
    """Only an owner may touch an owner, or make someone an owner."""
    if (target_role == "owner" or new_role == "owner") and ctx.role != "owner":
        raise Forbidden("only an owner can change an owner, or make someone an owner")


def invite(session: Session, ctx: OrgContext, body: api.InvitationCreate) -> api.MemberOut:
    repo = MembersRepository(session, ctx.org_id)
    _guard_role_change(ctx, "viewer", body.role)
    email = body.email.strip().lower()
    for m in repo.members():
        if m.user.email.lower() == email:
            raise Conflict(f"{email} is already a member")
    invitation = repo.invitation_for(email)
    if invitation is None:
        invitation = Invitation(org_id=ctx.org_id, email=email, role=body.role, invited_by=ctx.user_id)
        session.add(invitation)
    else:
        invitation.role = body.role
        invitation.accepted_at = None
    session.flush()
    session.refresh(invitation)
    events.record(session, ctx.org_id, "member.invited", f"{email} invited as {body.role}", actor_id=ctx.user_id)
    return _invite_out(invitation)


def cancel_invitation(session: Session, ctx: OrgContext, invitation_id: uuid.UUID) -> None:
    repo = MembersRepository(session, ctx.org_id)
    invitation = repo.invitation(invitation_id)
    if invitation is None or invitation.accepted_at is not None:
        raise NotFound("invitation not found")
    _guard_role_change(ctx, invitation.role, None)
    session.delete(invitation)
    session.flush()


def _membership(repo: MembersRepository, user_id: uuid.UUID) -> Membership:
    m = repo.membership(user_id)
    if m is None:
        raise NotFound("member not found")
    return m


def update_member(session: Session, ctx: OrgContext, user_id: uuid.UUID, body: api.MemberUpdate) -> api.MemberOut:
    repo = MembersRepository(session, ctx.org_id)
    m = _membership(repo, user_id)
    _guard_role_change(ctx, m.role, body.role)
    if m.role == "owner" and body.role != "owner" and repo.owners() <= 1:
        raise Conflict("an organisation needs at least one owner")
    m.role = body.role
    session.flush()
    events.record(session, ctx.org_id, "member.role", f"{m.user.email} is now {body.role}", actor_id=ctx.user_id)
    return api.MemberOut(
        user_id=m.user_id,
        email=m.user.email,
        name=m.user.name,
        role=m.role,  # type: ignore[arg-type]
        status="active",
        created_at=m.created_at,
    )


def remove_member(session: Session, ctx: OrgContext, user_id: uuid.UUID) -> None:
    repo = MembersRepository(session, ctx.org_id)
    m = _membership(repo, user_id)
    _guard_role_change(ctx, m.role, None)
    if m.role == "owner" and repo.owners() <= 1:
        raise Conflict("an organisation needs at least one owner")
    email = m.user.email
    session.delete(m)
    session.flush()
    events.record(session, ctx.org_id, "member.removed", f"{email} removed", actor_id=ctx.user_id)


# ---------------- usage and spend ----------------


def _month_bounds(month: str | None) -> tuple[str, date, date]:
    today = datetime.now(UTC).date()
    if month is None:
        start = today.replace(day=1)
    else:
        try:
            start = datetime.strptime(month, "%Y-%m").date()
        except ValueError as e:
            raise BadRequest("month must look like 2026-12") from e
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start.strftime("%Y-%m"), start, end


def usage(session: Session, ctx: OrgContext, month: str | None) -> api.UsageOut:
    label, start, end = _month_bounds(month)
    org = MembersRepository(session, ctx.org_id).org()
    rows = UsageRepository(session, ctx.org_id).between(start, end)
    settings = org.settings or {}
    return api.UsageOut(
        plan=org.plan,
        month=label,
        pages=sum(r.pages for r in rows),
        page_quota=int(settings.get("page_quota", DEFAULT_ORG_SETTINGS["page_quota"])),
        documents=sum(r.documents for r in rows),
        cost_usd=round(sum(r.cost_usd for r in rows), 6),
        spend_cap_usd=float(settings.get("spend_cap_usd", 0.0)),
        days=[
            api.UsageDay(day=r.day, pages=r.pages, documents=r.documents, cost_usd=round(r.cost_usd, 6)) for r in rows
        ],
    )


def spend_cap(session: Session, settings: Settings, org: Org) -> float:
    """Dollars a paid call may still spend now: the server cap, and what is left of the org's monthly cap."""
    _, start, end = _month_bounds(None)
    org_cap = float((org.settings or {}).get("spend_cap_usd", 0.0))
    left = max(0.0, org_cap - UsageRepository(session, org.id).cost_between(start, end))
    return max(0.0, min(settings.llm_max_cost_usd, left))

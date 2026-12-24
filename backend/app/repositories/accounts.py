"""Users, orgs, memberships, invitations and API keys.

Two kinds of access here:
  * AccountsDirectory takes a SYSTEM session: "which orgs is this person in?" or "whose key is this?"
    are questions asked before we know the org, so RLS cannot answer them.
  * MembersRepository takes an ORG session, like every other repository.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import ApiKey, Invitation, Membership, Org, User
from app.ports import Identity
from app.repositories.base import OrgRepository


class EmailTaken(Exception):
    """Another account already uses this email (e.g. a dev user and a Supabase user with one address)."""


class AccountsDirectory:
    def __init__(self, session: Session) -> None:
        self.session = session

    def upsert_user(self, identity: Identity) -> User:
        """Create the user row on their first request; keep email/name fresh afterwards."""
        user = self.session.get(User, identity.user_id)
        if user is None:
            other = self.session.scalar(select(User).where(func.lower(User.email) == identity.email.lower()))
            if other is not None:
                raise EmailTaken(identity.email)
            user = User(id=identity.user_id, email=identity.email, name=identity.name)
            self.session.add(user)
        else:
            user.email = identity.email
            if identity.name and not user.name:
                user.name = identity.name
        self.session.flush()
        return user

    def accept_invitations(self, user: User) -> int:
        """Turn every open invitation for this email into a membership (first sign-in after an invite)."""
        invites = self.session.scalars(
            select(Invitation).where(
                func.lower(Invitation.email) == user.email.lower(), Invitation.accepted_at.is_(None)
            )
        ).all()
        for invite in invites:
            if self.session.get(Membership, (invite.org_id, user.id)) is None:
                self.session.add(Membership(org_id=invite.org_id, user_id=user.id, role=invite.role))
            invite.accepted_at = datetime.now(UTC)
        self.session.flush()
        return len(invites)

    def memberships(self, user_id: uuid.UUID) -> list[tuple[Membership, Org]]:
        rows = self.session.execute(
            select(Membership, Org)
            .join(Org, Org.id == Membership.org_id)
            .where(Membership.user_id == user_id)
            .order_by(Membership.created_at, Org.name)
        ).all()
        return [(m, o) for m, o in rows]

    def api_key_by_hash(self, key_hash: str) -> ApiKey | None:
        return self.session.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.revoked_at.is_(None)))

    def create_org(self, name: str, region: str, settings: dict[str, object], owner_id: uuid.UUID) -> Org:
        org = Org(name=name, region=region, plan="team", settings=settings)
        self.session.add(org)
        self.session.flush()
        self.session.add(Membership(org_id=org.id, user_id=owner_id, role="owner"))
        self.session.flush()
        self.session.refresh(org)
        return org


class MembersRepository(OrgRepository):
    def org(self) -> Org:
        org = self.session.get(Org, self.org_id)
        if org is None:
            raise LookupError("org not found")
        return org

    def members(self) -> list[Membership]:
        return list(
            self.session.scalars(
                select(Membership).where(Membership.org_id == self.org_id).order_by(Membership.created_at)
            ).all()
        )

    def membership(self, user_id: uuid.UUID) -> Membership | None:
        return self.session.scalar(
            select(Membership).where(Membership.org_id == self.org_id, Membership.user_id == user_id)
        )

    def owners(self) -> int:
        return (
            self.session.scalar(
                select(func.count()).where(Membership.org_id == self.org_id, Membership.role == "owner")
            )
            or 0
        )

    def pending_invitations(self) -> list[Invitation]:
        return list(
            self.session.scalars(
                select(Invitation)
                .where(Invitation.org_id == self.org_id, Invitation.accepted_at.is_(None))
                .order_by(Invitation.created_at)
            ).all()
        )

    def invitation(self, invitation_id: uuid.UUID) -> Invitation | None:
        return self.session.scalar(
            select(Invitation).where(Invitation.org_id == self.org_id, Invitation.id == invitation_id)
        )

    def invitation_for(self, email: str) -> Invitation | None:
        return self.session.scalar(
            select(Invitation).where(Invitation.org_id == self.org_id, func.lower(Invitation.email) == email.lower())
        )

    def api_keys(self) -> list[ApiKey]:
        return list(
            self.session.scalars(
                select(ApiKey).where(ApiKey.org_id == self.org_id).order_by(ApiKey.created_at.desc())
            ).all()
        )

    def api_key(self, key_id: uuid.UUID) -> ApiKey | None:
        return self.session.scalar(select(ApiKey).where(ApiKey.org_id == self.org_id, ApiKey.id == key_id))


def users_by_id(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, User]:
    """Users are not org data (no RLS), so any session may read the few we need for display."""
    if not ids:
        return {}
    return {u.id: u for u in session.scalars(select(User).where(User.id.in_(ids))).all()}

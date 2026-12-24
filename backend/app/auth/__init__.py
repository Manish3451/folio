"""Authentication: who is calling (a person with a token, or an API key), and in which org.

    Authorization: Bearer <supabase jwt> ──▶ SupabaseJWTAuth ─┐
    X-Dev-User: email (dev only)         ──▶ DevAuth         ─┼──▶ Principal ──▶ OrgContext (org + role)
    Authorization: Bearer fol_live_…     ──▶ api key lookup  ─┘
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.auth.dev import DevAuth
from app.auth.errors import AuthError
from app.auth.supabase import SupabaseJWTAuth
from app.core.config import Settings
from app.ports import AuthPort, Identity

ROLE_RANK = {"viewer": 0, "reviewer": 1, "admin": 2, "owner": 3}


@dataclass(frozen=True)
class Principal:
    """The caller. Exactly one of `identity` (a person) or `api_key_id` (a key bound to one org) is set."""

    identity: Identity | None = None
    api_key_id: uuid.UUID | None = None
    key_org_id: uuid.UUID | None = None
    key_role: str | None = None

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.identity.user_id if self.identity else None


@dataclass(frozen=True)
class OrgContext:
    """The org a request runs in and the caller's role there. Every org route depends on this."""

    org_id: uuid.UUID
    role: str
    user_id: uuid.UUID | None
    api_key_id: uuid.UUID | None = None

    def at_least(self, role: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[role]


def make_auth(settings: Settings) -> AuthPort:
    if settings.auth_mode == "supabase":
        return SupabaseJWTAuth(settings)
    return DevAuth(settings)


def allowed_emails(settings: Settings) -> set[str]:
    return {e.strip().lower() for e in settings.allowed_emails.split(",") if e.strip()}


__all__ = ["AuthError", "OrgContext", "Principal", "ROLE_RANK", "allowed_emails", "make_auth"]

"""Dev login: the browser sends `X-Dev-User: you@example.com` and that is who you are.

Why it exists: you can run Folio on your laptop without a Supabase project. Why it is safe: it is
refused when ENV=prod, and the user id is derived from the email (uuid5), so the same email is
always the same user across restarts.

    X-Dev-User: ana@example.com ──▶ Identity(user_id=uuid5("folio-dev:ana@example.com"), email=...)
"""

from __future__ import annotations

import re
import uuid

from app.auth.errors import AuthError
from app.core.config import Settings
from app.ports import Identity

DEV_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://folio.local/dev-users")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def dev_user_id(email: str) -> uuid.UUID:
    return uuid.uuid5(DEV_NAMESPACE, email.strip().lower())


class DevAuth:
    """AuthPort for local runs and tests. The "token" is the email itself."""

    def __init__(self, settings: Settings) -> None:
        if settings.env == "prod":
            raise RuntimeError("AUTH_MODE=dev is not allowed when ENV=prod")

    def authenticate(self, token: str) -> Identity:
        email = token.strip().lower()
        if not _EMAIL.match(email):
            raise AuthError("sign in required (dev mode: send X-Dev-User: you@example.com)")
        return Identity(user_id=dev_user_id(email), email=email, name=email.split("@")[0])

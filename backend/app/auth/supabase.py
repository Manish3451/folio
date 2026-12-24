"""Supabase login: check the access token (a JWT) the browser got when the person signed in.

A JWT is three base64 parts: header.payload.signature. Supabase signs it one of two ways:
    new projects: a private key (ES256 / RS256). We check it with the PUBLIC key from
        {SUPABASE_URL}/auth/v1/.well-known/jwks.json (fetched once, cached).
    older projects: a shared secret (HS256), when SUPABASE_JWT_SECRET is set.
Then: "exp" not passed, "aud" == "authenticated" (a signed-in person, not the public anon key),
and for the public-key path the issuer must be this project.

Adapted from Continuity's backend/app/auth.py, wrapped as an AuthPort adapter.
"""

from __future__ import annotations

import uuid
from typing import Any

import jwt

from app.auth.errors import AuthError
from app.core.config import Settings
from app.ports import Identity

AUDIENCE = "authenticated"
_REQUIRED = {"require": ["exp", "aud", "sub"]}


class SupabaseJWTAuth:
    def __init__(self, settings: Settings, jwks_client: jwt.PyJWKClient | None = None) -> None:
        if not settings.supabase_jwt_secret and not settings.supabase_url:
            raise RuntimeError("AUTH_MODE=supabase needs SUPABASE_URL (or SUPABASE_JWT_SECRET)")
        self._secret = settings.supabase_jwt_secret
        self._issuer = settings.supabase_url.rstrip("/") + "/auth/v1"
        self._jwks = jwks_client

    def _jwks_client(self) -> jwt.PyJWKClient:
        """The project's public keys, fetched on first use and cached (a rotated key id fetches again)."""
        if self._jwks is None:
            self._jwks = jwt.PyJWKClient(self._issuer + "/.well-known/jwks.json", cache_keys=True, timeout=10)
        return self._jwks

    def _decode(self, token: str) -> dict[str, Any]:
        if self._secret:
            return jwt.decode(token, self._secret, algorithms=["HS256"], audience=AUDIENCE, options=_REQUIRED)
        try:
            key = self._jwks_client().get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientError as e:
            raise jwt.InvalidTokenError(str(e)) from e
        return jwt.decode(
            token, key, algorithms=["ES256", "RS256"], audience=AUDIENCE, issuer=self._issuer, options=_REQUIRED
        )

    def authenticate(self, token: str) -> Identity:
        try:
            claims = self._decode(token)
        except jwt.ExpiredSignatureError as e:
            raise AuthError("sign-in expired, please sign in again") from e
        except jwt.InvalidTokenError as e:
            raise AuthError("invalid sign-in token") from e
        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except ValueError as e:
            raise AuthError("invalid sign-in token") from e
        email = str(claims.get("email") or "").lower()
        if not email:
            raise AuthError("sign-in token has no email")
        meta = claims.get("user_metadata") or {}
        name = str(meta.get("full_name") or meta.get("name") or email.split("@")[0])
        return Identity(user_id=user_id, email=email, name=name)

"""DevAuth and SupabaseJWTAuth (HS256 secret and ES256 public key), and API key helpers."""

from __future__ import annotations

import time
import uuid
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth.api_keys import hash_key, is_api_key, new_key
from app.auth.dev import DevAuth, dev_user_id
from app.auth.errors import AuthError
from app.auth.supabase import SupabaseJWTAuth
from app.core.config import Settings

SUB = "6f1c2a7e-1111-4222-8333-944455556666"


def _claims(**over: Any) -> dict[str, Any]:
    base = {"sub": SUB, "email": "Ana@Example.com", "aud": "authenticated", "exp": int(time.time()) + 600}
    base.update(over)
    return base


def test_dev_auth_is_deterministic_and_refused_in_prod() -> None:
    auth = DevAuth(Settings(env="dev"))
    a = auth.authenticate("Ana@Example.com ")
    assert (
        a.email == "ana@example.com"
        and a.user_id == dev_user_id("ana@example.com") == auth.authenticate("ana@example.com").user_id
    )
    with pytest.raises(AuthError):
        auth.authenticate("not-an-email")
    with pytest.raises(RuntimeError):
        DevAuth(Settings(env="prod"))


def test_hs256_secret() -> None:
    auth = SupabaseJWTAuth(Settings(auth_mode="supabase", supabase_jwt_secret="s3cret" * 6))
    identity = auth.authenticate(jwt.encode(_claims(), "s3cret" * 6, algorithm="HS256"))
    assert identity.user_id == uuid.UUID(SUB) and identity.email == "ana@example.com"
    for bad in (
        jwt.encode(_claims(exp=int(time.time()) - 5), "s3cret" * 6, algorithm="HS256"),
        jwt.encode(_claims(aud="anon"), "s3cret" * 6, algorithm="HS256"),
        jwt.encode(_claims(), "other" * 8, algorithm="HS256"),
        "garbage",
    ):
        with pytest.raises(AuthError) as err:
            auth.authenticate(bad)
        assert err.value.status_code == 401


class _Key:
    def __init__(self, key: Any) -> None:
        self.key = key


class _FakeJWKS:
    """Stands in for PyJWKClient: hands out the public key (the real one fetches it over HTTPS once)."""

    def __init__(self, public_key: Any) -> None:
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token: str) -> _Key:
        return _Key(self.public_key)


def test_es256_public_key_and_issuer() -> None:
    private = ec.generate_private_key(ec.SECP256R1())
    url = "https://proj.supabase.co"
    auth = SupabaseJWTAuth(
        Settings(auth_mode="supabase", supabase_url=url),
        jwks_client=_FakeJWKS(private.public_key()),  # type: ignore[arg-type]
    )
    good = jwt.encode(_claims(iss=f"{url}/auth/v1", user_metadata={"full_name": "Ana V"}), private, algorithm="ES256")
    assert auth.authenticate(good).name == "Ana V"
    wrong_issuer = jwt.encode(_claims(iss="https://evil.example/auth/v1"), private, algorithm="ES256")
    with pytest.raises(AuthError):
        auth.authenticate(wrong_issuer)


def test_supabase_needs_configuration() -> None:
    with pytest.raises(RuntimeError):
        SupabaseJWTAuth(Settings(auth_mode="supabase", supabase_url="", supabase_jwt_secret=""))


def test_api_keys_are_random_and_hashed() -> None:
    key, digest = new_key()
    other, _ = new_key()
    assert is_api_key(key) and key != other and len(key) > 30
    assert digest == hash_key(key) and len(digest) == 64 and key not in digest

"""API keys for server-to-server calls: `Authorization: Bearer fol_live_<random>`.

Only a SHA-256 hash is stored, like a password: if the database leaks, the keys still do not work.
A plain (unsalted) hash is enough here because the key is 32 random characters, not a guessable word.

    new_key() ──▶ ("fol_live_Q3x…8k2Q", sha256 hex) ──▶ the key is shown once, the hash is saved
    request  ──▶ hash_key(bearer) ──▶ look up api_keys.key_hash ──▶ org + role of that key
"""

from __future__ import annotations

import hashlib
import secrets

KEY_PREFIX = "fol_live_"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_key() -> tuple[str, str]:
    key = KEY_PREFIX + secrets.token_urlsafe(24)
    return key, hash_key(key)


def is_api_key(token: str) -> bool:
    return token.startswith(KEY_PREFIX)


def display(last4: str) -> str:
    return f"{KEY_PREFIX}…{last4}"

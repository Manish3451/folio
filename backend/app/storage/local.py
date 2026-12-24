"""Files on the local disk (laptop, tests, a single container with a volume).

Signed URLs: the browser must be able to show a page image with a plain <img src>, which cannot send
an Authorization header. So we hand out a short-lived token that itself proves "the server allowed
this path until time T":

    token = base64url({"p": path, "e": expires_unix}) + "." + hmac_sha256(SIGNING_SECRET, that base64)
    GET /v1/files/{token} ──▶ check hmac + expiry ──▶ file bytes

Anyone can read the path inside the token, but nobody can change it or extend it without the secret.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import shutil
import time
from pathlib import Path


class InvalidToken(Exception):
    """The signed URL token was changed, made with another secret, or has expired."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class LocalDiskStorage:
    def __init__(self, root: Path, signing_secret: str, public_url: str) -> None:
        self.root = root.resolve()
        self.secret = signing_secret.encode()
        self.public_url = public_url.rstrip("/")

    def _file(self, path: str) -> Path:
        """Map a storage path to a file under root, refusing anything that escapes it (../)."""
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError(f"path outside storage: {path}")
        return target

    def put(self, path: str, data: bytes, content_type: str) -> None:
        target = self._file(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(target)  # atomic: a reader never sees half a file

    def get(self, path: str) -> bytes:
        try:
            return self._file(path).read_bytes()
        except FileNotFoundError as e:
            raise FileNotFoundError(path) from e

    def delete_prefix(self, prefix: str) -> None:
        target = self._file(prefix)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink()

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self.secret, body.encode(), hashlib.sha256).digest())

    def make_token(self, path: str, expires_in: int = 300) -> str:
        body = _b64(json.dumps({"p": path, "e": int(time.time()) + expires_in}).encode())
        return f"{body}.{self._sign(body)}"

    def signed_url(self, path: str, expires_in: int = 300) -> str:
        return f"{self.public_url}/v1/files/{self.make_token(path, expires_in)}"

    def resolve_token(self, token: str) -> str:
        """The storage path inside a valid token. Raises InvalidToken otherwise."""
        body, _, sig = token.partition(".")
        if not sig or not hmac.compare_digest(sig, self._sign(body)):
            raise InvalidToken("bad signature")
        try:
            claims = json.loads(_unb64(body))
        except ValueError as e:
            raise InvalidToken("bad token") from e
        if int(claims.get("e", 0)) < time.time():
            raise InvalidToken("link expired")
        return str(claims["p"])

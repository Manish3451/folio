"""The one exception every auth adapter raises, so the API can turn it into a clean 401 or 403."""

from __future__ import annotations


class AuthError(Exception):
    """A missing, bad or expired credential (401), or a valid one that is not allowed in (403)."""

    def __init__(self, detail: str, status_code: int = 401) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code

"""Files in Supabase Storage, talked to over plain HTTP (no SDK, so tests can fake it with httpx.MockTransport).

    put     POST   {SUPABASE_URL}/storage/v1/object/{bucket}/{path}         (x-upsert: true)
    get     GET    {SUPABASE_URL}/storage/v1/object/{bucket}/{path}
    list    POST   {SUPABASE_URL}/storage/v1/object/list/{bucket}           {"prefix": "orgs/…/"}
    delete  DELETE {SUPABASE_URL}/storage/v1/object/{bucket}                {"prefixes": [paths]}
    sign    POST   {SUPABASE_URL}/storage/v1/object/sign/{bucket}/{path}    {"expiresIn": 300}

The service key is server-only (it bypasses Storage policies). The browser only ever gets signed URLs.
"""

from __future__ import annotations

import httpx


class StorageError(Exception):
    """Supabase Storage answered with an error."""


class SupabaseStorage:
    def __init__(
        self, url: str, service_key: str, bucket: str, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        if not url or not service_key:
            raise RuntimeError("STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY")
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self.client = httpx.Client(
            transport=transport,
            timeout=30,
            headers={"Authorization": f"Bearer {service_key}", "apikey": service_key},
        )

    def _check(self, response: httpx.Response, what: str) -> httpx.Response:
        if response.status_code == 404 or (response.status_code == 400 and "not found" in response.text.lower()):
            raise FileNotFoundError(what)
        if response.status_code >= 400:
            raise StorageError(f"storage {what}: HTTP {response.status_code} {response.text[:200]}")
        return response

    def put(self, path: str, data: bytes, content_type: str) -> None:
        r = self.client.post(
            f"{self.base}/object/{self.bucket}/{path}",
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        self._check(r, f"put {path}")

    def get(self, path: str) -> bytes:
        return self._check(self.client.get(f"{self.base}/object/{self.bucket}/{path}"), path).content

    def _list(self, prefix: str) -> list[str]:
        """Every file path under prefix. Supabase lists one folder level at a time, so we walk down."""
        folder = prefix.rstrip("/")
        r = self._check(
            self.client.post(f"{self.base}/object/list/{self.bucket}", json={"prefix": folder, "limit": 1000}),
            f"list {prefix}",
        )
        paths: list[str] = []
        for entry in r.json():
            child = f"{folder}/{entry['name']}"
            if entry.get("id") is None:  # a folder has no id
                paths.extend(self._list(child))
            else:
                paths.append(child)
        return paths

    def delete_prefix(self, prefix: str) -> None:
        paths = self._list(prefix)
        for i in range(0, len(paths), 100):
            r = self.client.request(
                "DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": paths[i : i + 100]}
            )
            self._check(r, f"delete {prefix}")

    def signed_url(self, path: str, expires_in: int = 300) -> str:
        r = self._check(
            self.client.post(f"{self.base}/object/sign/{self.bucket}/{path}", json={"expiresIn": expires_in}),
            f"sign {path}",
        )
        signed = r.json().get("signedURL") or r.json().get("signedUrl")
        if not signed:
            raise StorageError(f"storage sign {path}: no signedURL in answer")
        return self.base + "/" + signed.lstrip("/")

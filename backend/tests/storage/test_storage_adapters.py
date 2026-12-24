"""LocalDiskStorage (files + signed tokens) and SupabaseStorage (HTTP calls, faked with httpx.MockTransport)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.storage import InvalidToken, LocalDiskStorage, SupabaseStorage, original_path, page_image_path


def test_local_put_get_delete_and_paths(tmp_path: Path) -> None:
    s = LocalDiskStorage(tmp_path, "secret", "http://localhost:8040/")
    s.put("orgs/o/documents/d/original.pdf", b"%PDF", "application/pdf")
    s.put("orgs/o/documents/d/pages/1.png", b"png", "image/png")
    assert s.get("orgs/o/documents/d/original.pdf") == b"%PDF"
    s.delete_prefix("orgs/o/documents/d")
    with pytest.raises(FileNotFoundError):
        s.get("orgs/o/documents/d/original.pdf")
    with pytest.raises(ValueError):
        s.put("../outside.txt", b"x", "text/plain")


def test_local_signed_tokens(tmp_path: Path) -> None:
    s = LocalDiskStorage(tmp_path, "secret", "http://localhost:8040/")
    url = s.signed_url("orgs/o/a.pdf", 60)
    assert url.startswith("http://localhost:8040/v1/files/")
    token = url.rsplit("/", 1)[1]
    assert s.resolve_token(token) == "orgs/o/a.pdf"
    with pytest.raises(InvalidToken):
        LocalDiskStorage(tmp_path, "another-secret", "http://x").resolve_token(token)
    with pytest.raises(InvalidToken):
        s.resolve_token(s.make_token("orgs/o/a.pdf", -1))


def test_storage_paths() -> None:
    import uuid

    org, doc = uuid.uuid4(), uuid.uuid4()
    assert original_path(org, doc, "image/jpeg") == f"orgs/{org}/documents/{doc}/original.jpg"
    assert page_image_path(org, doc, 3) == f"orgs/{org}/documents/{doc}/pages/3.png"


def test_supabase_storage_over_http() -> None:
    files: dict[str, bytes] = {}
    calls: list[tuple[str, str]] = []

    def handle(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        assert req.headers["authorization"] == "Bearer service-key" and req.headers["apikey"] == "service-key"
        path = req.url.path.removeprefix("/storage/v1")
        if req.method == "POST" and path.startswith("/object/sign/folio/"):
            return httpx.Response(200, json={"signedURL": "/object/sign/folio/x?token=abc"})
        if req.method == "POST" and path == "/object/list/folio":
            prefix = json.loads(req.content)["prefix"]
            names = sorted({k[len(prefix) + 1 :].split("/")[0] for k in files if k.startswith(prefix + "/")})
            return httpx.Response(
                200,
                json=[{"name": n, "id": "1" if f"{prefix}/{n}" in files else None} for n in names],
            )
        if req.method == "POST" and path.startswith("/object/folio/"):
            assert req.headers["x-upsert"] == "true"
            files[path.removeprefix("/object/folio/")] = req.content
            return httpx.Response(200, json={"Key": path})
        if req.method == "GET" and path.startswith("/object/folio/"):
            key = path.removeprefix("/object/folio/")
            return httpx.Response(200, content=files[key]) if key in files else httpx.Response(404)
        if req.method == "DELETE" and path == "/object/folio":
            for key in json.loads(req.content)["prefixes"]:
                files.pop(key, None)
            return httpx.Response(200, json=[])
        return httpx.Response(500)

    s = SupabaseStorage("https://proj.supabase.co/", "service-key", "folio", transport=httpx.MockTransport(handle))
    s.put("orgs/o/documents/d/original.pdf", b"%PDF", "application/pdf")
    s.put("orgs/o/documents/d/pages/1.png", b"png", "image/png")
    assert s.get("orgs/o/documents/d/original.pdf") == b"%PDF"
    assert s.signed_url("orgs/o/documents/d/original.pdf", 120) == (
        "https://proj.supabase.co/storage/v1/object/sign/folio/x?token=abc"
    )
    s.delete_prefix("orgs/o/documents/d")
    assert files == {}
    with pytest.raises(FileNotFoundError):
        s.get("orgs/o/documents/d/original.pdf")
    assert ("DELETE", "/storage/v1/object/folio") in calls

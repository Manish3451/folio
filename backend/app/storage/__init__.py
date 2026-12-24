"""Where files live. One StoragePort, two adapters, picked by STORAGE_BACKEND.

Paths are the same in both:  orgs/{org_id}/documents/{document_id}/original.pdf
                             orgs/{org_id}/documents/{document_id}/pages/{n}.png
Putting the org first means one prefix holds everything of an org (and a Storage policy can check it).
"""

from __future__ import annotations

import uuid
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.ports import StoragePort
from app.storage.local import InvalidToken, LocalDiskStorage
from app.storage.supabase import SupabaseStorage

EXTENSIONS = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}


def document_prefix(org_id: uuid.UUID, document_id: uuid.UUID) -> str:
    return f"orgs/{org_id}/documents/{document_id}"


def original_path(org_id: uuid.UUID, document_id: uuid.UUID, mime: str) -> str:
    return f"{document_prefix(org_id, document_id)}/original.{EXTENSIONS.get(mime, 'bin')}"


def page_image_path(org_id: uuid.UUID, document_id: uuid.UUID, number: int) -> str:
    return f"{document_prefix(org_id, document_id)}/pages/{number}.png"


def make_storage(settings: Settings) -> StoragePort:
    if settings.storage_backend == "supabase":
        return SupabaseStorage(settings.supabase_url, settings.supabase_service_key, settings.supabase_bucket)
    return LocalDiskStorage(settings.storage_dir, settings.signing_secret, settings.public_url)


@lru_cache
def default_storage() -> StoragePort:
    """The process-wide storage built from the environment (the worker and CLI use it)."""
    return make_storage(get_settings())


__all__ = [
    "InvalidToken",
    "LocalDiskStorage",
    "SupabaseStorage",
    "default_storage",
    "document_prefix",
    "make_storage",
    "original_path",
    "page_image_path",
]

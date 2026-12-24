"""Documents: upload, list, detail, pages, timeline, JSON export, reprocess, send to review, delete."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile

from app.api.deps import Admin, OrgDB, Reviewer, Viewer, get_platform
from app.auth import OrgContext
from app.repositories.documents import DocumentFilters
from app.schemas import api
from app.services import documents
from app.services.errors import PayloadTooLarge
from app.services.platform import Platform
from app.services.review import item_out

router = APIRouter(tags=["documents"])
PlatformDep = Annotated[Platform, Depends(get_platform)]
StatusFilter = Literal[
    "queued", "reading", "classifying", "extracting", "verifying", "done", "needs_review", "failed", "processing"
]


def read_upload(file: UploadFile, platform: Platform) -> bytes:
    """Read at most MAX_UPLOAD_MB + 1 byte: enough to know it is too big, without holding a huge file."""
    limit = platform.settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise PayloadTooLarge(f"file is larger than {platform.settings.max_upload_mb} MB")
    return data


def accept_upload(
    db: OrgDB,
    ctx: OrgContext,
    platform: Platform,
    file: UploadFile,
    case_id: uuid.UUID | None,
    pipeline: str | None,
    idempotency_key: str | None,
) -> api.UploadAccepted:
    item = documents.UploadInput(
        filename=file.filename or "upload",
        data=read_upload(file, platform),
        idempotency_key=idempotency_key,
        case_id=case_id,
        pipeline=pipeline or "rules",
    )
    return documents.upload(db, ctx, platform, item)


@router.post("/documents", response_model=api.UploadAccepted, status_code=202)
def upload(
    ctx: Reviewer,
    db: OrgDB,
    platform: PlatformDep,
    file: Annotated[UploadFile, File()],
    case_id: Annotated[uuid.UUID | None, Form()] = None,
    pipeline: Annotated[api.PipelineName | None, Form()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
) -> api.UploadAccepted:
    """Store the file and queue it. Answers at once with 202; poll GET /v1/documents/{id} or use a webhook."""
    return accept_upload(db, ctx, platform, file, case_id, pipeline, idempotency_key)


@router.get("/documents", response_model=api.DocumentPage)
def list_documents(
    ctx: Viewer,
    db: OrgDB,
    status: StatusFilter | None = None,
    type: Annotated[str | None, Query(max_length=60)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    case_id: uuid.UUID | None = None,
    days: Annotated[int | None, Query(ge=1, le=365)] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> api.DocumentPage:
    filters = DocumentFilters(status=status, doc_type=type, q=q, case_id=case_id, days=days)
    return documents.list_documents(db, ctx, filters, cursor, limit)


@router.get("/documents/{document_id}", response_model=api.DocumentDetail)
def get_document(document_id: uuid.UUID, ctx: Viewer, db: OrgDB, platform: PlatformDep) -> api.DocumentDetail:
    return documents.detail(db, ctx, platform, document_id)


@router.get("/documents/{document_id}/pages/{number}", response_model=api.PageDetail)
def get_page(document_id: uuid.UUID, number: int, ctx: Viewer, db: OrgDB, platform: PlatformDep) -> api.PageDetail:
    return documents.page(db, ctx, platform, document_id, number)


@router.get("/documents/{document_id}/events", response_model=list[api.EventOut])
def get_events(document_id: uuid.UUID, ctx: Viewer, db: OrgDB) -> list[api.EventOut]:
    return documents.timeline(db, ctx, document_id)


@router.get(
    "/documents/{document_id}/json",
    response_class=Response,
    responses={200: {"content": {"application/json": {}}, "description": "extraction data with evidence"}},
)
def download_json(document_id: uuid.UUID, ctx: Viewer, db: OrgDB) -> Response:
    filename, body = documents.export_json(db, ctx, document_id)
    return Response(
        body, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/documents/{document_id}/reprocess", response_model=api.UploadAccepted, status_code=202)
def reprocess(
    document_id: uuid.UUID, body: api.ReprocessRequest, ctx: Reviewer, db: OrgDB, platform: PlatformDep
) -> api.UploadAccepted:
    return documents.reprocess(db, ctx, platform, document_id, body)


@router.post("/documents/{document_id}/review", response_model=api.ReviewItemOut)
def send_to_review(
    document_id: uuid.UUID, body: api.SendToReviewRequest, ctx: Reviewer, db: OrgDB
) -> api.ReviewItemOut:
    item, _ = documents.send_to_review(db, ctx, document_id, body)
    return item_out(db, ctx.org_id, item)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, ctx: Admin, db: OrgDB, platform: PlatformDep) -> Response:
    documents.delete_document(db, ctx, platform, document_id)
    return Response(status_code=204)

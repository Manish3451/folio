"""The public API contract: every request and response body under /v1. frontend/src/api/types.ts mirrors this file.

Rules for this file:
  * Only shapes, no logic. Services build these from database rows.
  * Ids are UUIDs, times are timezone-aware datetimes (ISO 8601 in JSON).
  * Anything a person may see as a number is a real stored value, never a placeholder.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl

from app.domain.checks import CheckStatus, ReviewReason, RuleKind
from app.domain.extraction import Classification, DroppedValue
from app.domain.parsed import Box, Strategy
from app.domain.schema import DocSchema
from app.domain.search import Answer, SearchMode

DocumentStatus = Literal[
    "queued", "reading", "classifying", "extracting", "verifying", "done", "needs_review", "failed"
]
Role = Literal["owner", "admin", "reviewer", "viewer"]
PipelineName = Literal["rules", "rules+llm", "vlm+llm", "router"]
WebhookEvent = Literal["document.done", "document.needs_review", "document.failed", "case.updated"]


class Problem(BaseModel):
    """Error body for every 4xx/5xx (FastAPI's {"detail": ...} shape)."""

    detail: str


# ---------------- health, auth, orgs ----------------


class ProviderStatus(BaseModel):
    key: Literal[
        "text", "ocr", "rules", "keyword_search", "llm", "vlm", "embeddings", "rerank", "azure_di", "llmwhisperer"
    ]
    name: str
    paid: bool
    configured: bool  # the server has what it needs (key, model)
    enabled: bool  # switched on for this org (always true for free providers that are configured)
    note: str = ""


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: bool
    worker_mode: str
    auth_mode: str


class AuthConfig(BaseModel):
    mode: Literal["dev", "supabase"]
    supabase_url: str | None = None
    supabase_anon_key: str | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str
    plan: str
    region: str
    settings: dict[str, Any]
    created_at: datetime


class MembershipOut(BaseModel):
    org: OrgOut
    role: Role


class Me(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]
    current_org_id: uuid.UUID | None  # the org this request runs in (X-Org-Id header, else the first one)
    role: Role | None


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    region: Literal["us-east", "eu-west"] = "us-east"
    template: Literal["invoice", "insurance_claim", "blank"] = "invoice"


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)


class MemberOut(BaseModel):
    user_id: uuid.UUID | None  # None for a pending invitation
    invitation_id: uuid.UUID | None = None
    email: str
    name: str
    role: Role
    status: Literal["active", "invited"]
    created_at: datetime


class InvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Role = "reviewer"


class MemberUpdate(BaseModel):
    role: Role


class UsageDay(BaseModel):
    day: date
    pages: int
    documents: int
    cost_usd: float


class UsageOut(BaseModel):
    plan: str
    month: str  # "2026-12"
    pages: int
    page_quota: int
    documents: int
    cost_usd: float
    spend_cap_usd: float
    days: list[UsageDay]


class ProvidersUpdate(BaseModel):
    """Per-org switches for paid providers. Turning one on has no effect unless the server has its key."""

    llm_enabled: bool | None = None
    vlm_enabled: bool | None = None
    embeddings_enabled: bool | None = None
    rerank_enabled: bool | None = None
    spend_cap_usd: float | None = Field(default=None, ge=0, le=1000)


# ---------------- documents ----------------


class UploadAccepted(BaseModel):
    document_id: uuid.UUID
    status: DocumentStatus
    duplicate: bool = False  # same content (sha256) in this org within the duplicate window
    duplicate_of: uuid.UUID | None = None
    idempotent_replay: bool = False  # same Idempotency-Key as an earlier upload: nothing new was queued


class DocumentSummary(BaseModel):
    id: uuid.UUID
    filename: str
    mime: str
    bytes: int
    status: DocumentStatus
    doc_type: str | None
    type_confidence: float | None
    page_count: int | None
    strategies: list[Strategy]  # distinct readers used, e.g. ["text"] or ["ocr", "vlm"]
    checks_passed: int
    checks_total: int
    review_reasons: list[str]
    case_id: uuid.UUID | None
    duplicate_of: uuid.UUID | None
    error: str | None
    cost_usd: float
    created_at: datetime
    done_at: datetime | None


class StatusCounts(BaseModel):
    all: int
    done: int
    needs_review: int
    processing: int  # queued + reading + classifying + extracting + verifying
    failed: int


class DocumentPage(BaseModel):
    items: list[DocumentSummary]
    next_cursor: str | None
    counts: StatusCounts


class PageSummary(BaseModel):
    number: int
    width: float
    height: float
    angle: float
    strategy: Strategy
    strategy_reason: str
    mean_confidence: float
    low_quality: bool
    seconds: float


class LineOut(BaseModel):
    number: int
    text: str
    confidence: float
    box: Box | None


class PageDetail(PageSummary):
    image_url: str | None  # short-lived signed URL of the rendered page PNG
    lines: list[LineOut]


class FieldOut(BaseModel):
    id: uuid.UUID
    path: str
    value: Any
    confidence: float
    page: int | None
    box: Box | None
    quote: str | None
    ocr_confidence: float | None
    source: Literal["rules", "table", "llm", "vlm", "human"]
    checks: list[str]  # names of checks that mention this field


class CheckOut(BaseModel):
    name: str
    kind: RuleKind
    status: CheckStatus
    blocking: bool
    message: str
    reason: ReviewReason | None
    field_paths: list[str]
    expected: Any = None


class ExtractionOut(BaseModel):
    id: uuid.UUID
    doc_type: str
    schema_version: int
    pipeline: PipelineName
    classification: Classification
    data: dict[str, Any]
    valid: bool
    validation_errors: list[str]
    warnings: list[str]
    dropped: list[DroppedValue]
    fields: list[FieldOut]
    checks: list[CheckOut]
    cost_usd: float
    seconds: float
    created_at: datetime


class DocumentDetail(DocumentSummary):
    pages: list[PageSummary]
    extraction: ExtractionOut | None
    review_item_id: uuid.UUID | None  # the open review item, if any
    original_url: str  # signed URL of the uploaded file


class EventOut(BaseModel):
    id: uuid.UUID
    kind: str
    message: str
    data: dict[str, Any]
    duration_ms: int | None
    actor_email: str | None
    created_at: datetime


class ReprocessRequest(BaseModel):
    pipeline: PipelineName | None = None


class SendToReviewRequest(BaseModel):
    note: str = Field(default="", max_length=2000)


# ---------------- pipeline view ----------------


class PipelineCard(BaseModel):
    document_id: uuid.UUID
    filename: str
    status: DocumentStatus
    page_count: int | None
    pages_read: int
    since: datetime


class PipelineToday(BaseModel):
    pages: int
    text_pages: int
    ocr_pages: int
    vlm_pages: int
    retries: int
    median_seconds: float | None
    done: int
    needs_review: int
    failed: int


class PipelineView(BaseModel):
    columns: dict[Literal["queued", "reading", "classifying", "extracting", "verifying"], list[PipelineCard]]
    today: PipelineToday
    vlm_available: bool


# ---------------- cases ----------------


class CaseCreate(BaseModel):
    kind: Literal["insurance_claim", "invoice_batch"] = "insurance_claim"
    title: str = Field(min_length=1, max_length=300)


class CaseCheckOut(BaseModel):
    name: str
    status: CheckStatus
    blocking: bool
    message: str
    reason: ReviewReason | None
    field_paths: list[str]


class CaseSummary(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    status: Literal["open", "needs_review", "done"]
    documents: int
    pages: int
    checks_passed: int
    checks_failed: int
    created_at: datetime
    updated_at: datetime


class CaseDetail(CaseSummary):
    items: list[DocumentSummary]
    checks: list[CaseCheckOut]
    facts: dict[str, Any]  # key values pulled from the case documents (claimant, policy number, ...)


# ---------------- review ----------------


class ReviewItemOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID | None
    case_id: uuid.UUID | None
    title: str  # filename, or case title
    subtitle: str  # vendor and type, or "case, 9 documents"
    reasons: list[ReviewReason]
    status: Literal["open", "approved", "corrected", "rejected"]
    assigned_to: UserOut | None
    note: str
    created_at: datetime
    closed_at: datetime | None


class ReviewCounts(BaseModel):
    all: int
    by_reason: dict[str, int]


class ReviewPage(BaseModel):
    items: list[ReviewItemOut]
    counts: ReviewCounts
    next_cursor: str | None


class ReviewItemDetail(ReviewItemOut):
    document: DocumentDetail | None
    case: CaseDetail | None
    failed_checks: list[CheckOut]


class CorrectionIn(BaseModel):
    path: str
    value: Any


class ReviewDecision(BaseModel):
    action: Literal["approve", "correct", "reject"]
    corrections: list[CorrectionIn] = Field(default_factory=list)
    note: str = Field(default="", max_length=2000)


class AssignRequest(BaseModel):
    user_id: uuid.UUID | None


# ---------------- ask ----------------


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    case_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None
    doc_type: str | None = None
    mode: SearchMode = "keyword"
    k: int = Field(default=6, ge=1, le=20)


AskResponse = Answer


class SearchModesOut(BaseModel):
    available: list[SearchMode]  # keyword always; hybrid when embeddings are on; hybrid_rerank when rerank is on
    default: SearchMode


# ---------------- schemas ----------------


class SchemaSummary(BaseModel):
    id: uuid.UUID
    doc_type: str
    title: str
    version: int
    fields: int
    is_template: bool
    is_active: bool
    created_at: datetime


class SchemaOut(SchemaSummary):
    definition: DocSchema
    json_schema: dict[str, Any]
    versions: list[int]


class SchemaCreate(BaseModel):
    definition: DocSchema


# ---------------- rules ----------------


class RuleCheckInfo(BaseModel):
    """One check implementation the rules editor can pick, with the parameters it takes."""

    check: str
    kind: RuleKind
    title: str
    description: str
    params_schema: dict[str, Any]  # JSON Schema of `params`
    doc_types: list[str]  # where it makes sense; ["*"] = any


class RuleOut(BaseModel):
    id: uuid.UUID
    doc_type: str
    name: str
    kind: RuleKind
    check: str
    params: dict[str, Any]
    blocking: bool
    enabled: bool
    description: str
    updated_at: datetime


class RuleIn(BaseModel):
    doc_type: str
    name: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9_.]+$")
    check: str
    params: dict[str, Any] = Field(default_factory=dict)
    blocking: bool = True
    enabled: bool = True
    description: str = ""


class RuleTestRequest(BaseModel):
    rule: RuleIn
    limit: int = Field(default=200, ge=1, le=1000)


class RuleTestExample(BaseModel):
    document_id: uuid.UUID
    filename: str
    message: str


class RuleTestResult(BaseModel):
    documents_tested: int
    would_fail: int
    newly_to_review: int  # documents that are done today and would go to review
    review_rate_before: float
    review_rate_after: float
    examples: list[RuleTestExample]


# ---------------- evals ----------------


class EvalMetrics(BaseModel):
    field_accuracy: float | None = None
    exact_match: float | None = None  # share of documents with every field right
    precision: float | None = None
    recall: float | None = None
    table_accuracy: float | None = None
    json_validity: float | None = None
    error_catch_rate: float | None = None  # planted errors that ended in review
    false_review_rate: float | None = None  # clean documents sent to review
    review_rate: float | None = None
    recall_at_1: float | None = None
    recall_at_5: float | None = None
    recall_at_10: float | None = None
    citation_accuracy: float | None = None
    latency_p50_s: float | None = None
    latency_p95_s: float | None = None
    cost_per_doc_usd: float | None = None


class EvalRunOut(BaseModel):
    id: uuid.UUID
    dataset: str
    pipeline: str
    status: Literal["queued", "running", "done", "failed"]
    synthetic: bool
    documents: int
    metrics: EvalMetrics
    per_field: dict[str, float]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class EvalRunRequest(BaseModel):
    dataset: Literal["invoices-synthetic", "claims-synthetic", "questions-synthetic"] = "invoices-synthetic"
    pipeline: Literal["A", "B", "C", "D", "E-keyword", "E-hybrid", "E-hybrid-rerank"] = "A"
    limit: int | None = Field(default=None, ge=1, le=500)


class CorrectionsSummary(BaseModel):
    fields: int
    documents: int


# ---------------- analytics ----------------


class AnalyticsDay(BaseModel):
    day: date
    processed: int
    to_review: int


class ReasonShare(BaseModel):
    reason: str
    count: int
    share: float


class TypeStats(BaseModel):
    doc_type: str
    documents: int
    straight_through: float
    p50_seconds: float | None
    p95_seconds: float | None
    cost_per_doc_usd: float


class Analytics(BaseModel):
    days: int
    documents: int
    straight_through_rate: float | None
    review_rate: float | None
    median_seconds: float | None
    p95_seconds: float | None
    per_day: list[AnalyticsDay]
    reasons: list[ReasonShare]
    by_type: list[TypeStats]
    strategies: dict[Strategy, int]  # pages read per strategy


# ---------------- integrations ----------------


class ApiKeyOut(BaseModel):
    id: uuid.UUID
    name: str
    display: str  # "fol_live_…8k2Q"
    role: Role
    created_by: str | None  # email
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: Literal["admin", "reviewer", "viewer"] = "admin"


class ApiKeyCreated(ApiKeyOut):
    key: str  # shown once


class WebhookOut(BaseModel):
    id: uuid.UUID
    url: str
    events: list[WebhookEvent]
    enabled: bool
    created_at: datetime
    last_status: Literal["ok", "failed", "pending"] | None
    failed_recent: int  # failed deliveries in the last 24 h


class WebhookCreate(BaseModel):
    url: HttpUrl
    events: list[WebhookEvent] = Field(min_length=1)


class WebhookUpdate(BaseModel):
    events: list[WebhookEvent] | None = None
    enabled: bool | None = None


class WebhookCreated(WebhookOut):
    secret: str  # shown once; receivers use it to check X-Folio-Signature


class WebhookDeliveryOut(BaseModel):
    id: uuid.UUID
    event: str
    status: Literal["pending", "ok", "failed"]
    attempts: int
    response_code: int | None
    error: str | None
    created_at: datetime
    delivered_at: datetime | None

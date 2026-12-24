/**
 * Every /v1 request and response body, mirroring backend/app/schemas/api.py (and the domain types it uses
 * from backend/app/domain/*.py) one to one. Ids are UUID strings, times are ISO 8601 strings.
 * Keep field names and optionality exactly as the Python file: a mismatch here is a bug.
 */

// ---------------- domain types ----------------

export type Strategy = "text" | "ocr" | "vlm";
export type CheckStatus = "pass" | "fail" | "warn";
export type RuleKind = "schema" | "required" | "arithmetic" | "evidence" | "confidence" | "business" | "cross_document";
export type ReviewReason =
  | "arithmetic"
  | "missing field"
  | "low confidence"
  | "unknown type"
  | "schema"
  | "evidence"
  | "duplicate"
  | "business rule"
  | "case mismatch"
  | "low quality page";
export type SearchMode = "keyword" | "hybrid" | "hybrid_rerank";
export type FieldType = "text" | "money" | "number" | "integer" | "date" | "boolean" | "enum" | "table";

/** Fractions of the page width/height, top-left origin. */
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface Classification {
  doc_type: string;
  confidence: number;
  method: "keywords" | "llm";
  scores: Record<string, number>;
  reason: string;
}

export interface DroppedValue {
  path: string;
  value: unknown;
  quote: string;
  reason: string;
}

export interface FieldSpec {
  name: string;
  type: FieldType;
  required: boolean;
  description: string;
  labels: string[];
  enum_values: string[];
  columns: FieldSpec[];
  /** The value may be printed without a label as the letterhead (big name at the top of page 1). */
  letterhead: boolean;
}

export interface DocSchema {
  doc_type: string;
  title: string;
  version: number;
  description: string;
  keywords: string[];
  fields: FieldSpec[];
}

export interface Citation {
  document_id: string;
  filename: string;
  page: number;
  quote: string;
  verified: boolean;
}

export interface AnswerSentence {
  text: string;
  citations: Citation[];
}

export interface Hit {
  chunk_id: string;
  document_id: string;
  filename: string;
  page_from: number;
  page_to: number;
  text: string;
  score: number;
  keyword_rank: number | null;
  vector_rank: number | null;
}

export interface Answer {
  question: string;
  sentences: AnswerSentence[];
  passages: Hit[];
  mode: SearchMode;
  method: "extractive" | "llm";
  answered: boolean;
  cost_usd: number;
}

// ---------------- enums of the API ----------------

export type DocumentStatus =
  | "queued"
  | "reading"
  | "classifying"
  | "extracting"
  | "verifying"
  | "done"
  | "needs_review"
  | "failed";
export type Role = "owner" | "admin" | "reviewer" | "viewer";
export type PipelineName = "rules" | "rules+llm" | "vlm+llm" | "router";
export type WebhookEvent = "document.done" | "document.needs_review" | "document.failed" | "case.updated";

export interface Problem {
  detail: string;
}

// ---------------- health, auth, orgs ----------------

export type ProviderKey =
  | "text"
  | "ocr"
  | "rules"
  | "keyword_search"
  | "llm"
  | "vlm"
  | "embeddings"
  | "rerank"
  | "azure_di"
  | "llmwhisperer";

export interface ProviderStatus {
  key: ProviderKey;
  name: string;
  paid: boolean;
  configured: boolean;
  enabled: boolean;
  note: string;
}

export interface Health {
  status: "ok" | "degraded";
  version: string;
  database: boolean;
  worker_mode: string;
  auth_mode: string;
}

export interface AuthConfig {
  mode: "dev" | "supabase";
  supabase_url: string | null;
  supabase_anon_key: string | null;
}

export interface UserOut {
  id: string;
  email: string;
  name: string;
}

export interface OrgOut {
  id: string;
  name: string;
  plan: string;
  region: string;
  settings: Record<string, unknown>;
  created_at: string;
}

export interface MembershipOut {
  org: OrgOut;
  role: Role;
}

export interface Me {
  user: UserOut;
  memberships: MembershipOut[];
  current_org_id: string | null;
  role: Role | null;
}

export type OrgTemplate = "invoice" | "insurance_claim" | "blank";

export interface OrgCreate {
  name: string;
  region?: "us-east" | "eu-west";
  template?: OrgTemplate;
}

export interface OrgUpdate {
  name?: string | null;
}

export interface MemberOut {
  user_id: string | null;
  invitation_id: string | null;
  email: string;
  name: string;
  role: Role;
  status: "active" | "invited";
  created_at: string;
}

export interface InvitationCreate {
  email: string;
  role?: Role;
}

export interface MemberUpdate {
  role: Role;
}

export interface UsageDay {
  day: string;
  pages: number;
  documents: number;
  cost_usd: number;
}

export interface UsageOut {
  plan: string;
  month: string;
  pages: number;
  page_quota: number;
  documents: number;
  cost_usd: number;
  spend_cap_usd: number;
  days: UsageDay[];
}

export interface ProvidersUpdate {
  llm_enabled?: boolean | null;
  vlm_enabled?: boolean | null;
  embeddings_enabled?: boolean | null;
  rerank_enabled?: boolean | null;
  spend_cap_usd?: number | null;
}

// ---------------- documents ----------------

export interface UploadAccepted {
  document_id: string;
  status: DocumentStatus;
  duplicate: boolean;
  duplicate_of: string | null;
  idempotent_replay: boolean;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  mime: string;
  bytes: number;
  status: DocumentStatus;
  doc_type: string | null;
  type_confidence: number | null;
  page_count: number | null;
  strategies: Strategy[];
  checks_passed: number;
  checks_total: number;
  review_reasons: string[];
  case_id: string | null;
  duplicate_of: string | null;
  error: string | null;
  cost_usd: number;
  created_at: string;
  done_at: string | null;
}

export interface StatusCounts {
  all: number;
  done: number;
  needs_review: number;
  processing: number;
  failed: number;
}

export interface DocumentPage {
  items: DocumentSummary[];
  next_cursor: string | null;
  counts: StatusCounts;
}

export interface PageSummary {
  number: number;
  width: number;
  height: number;
  angle: number;
  strategy: Strategy;
  strategy_reason: string;
  mean_confidence: number;
  low_quality: boolean;
  seconds: number;
}

export interface LineOut {
  number: number;
  text: string;
  confidence: number;
  box: Box | null;
}

export interface PageDetail extends PageSummary {
  image_url: string | null;
  lines: LineOut[];
}

export type FieldSource = "rules" | "table" | "llm" | "vlm" | "human";

export interface FieldOut {
  id: string;
  path: string;
  value: unknown;
  confidence: number;
  page: number | null;
  box: Box | null;
  quote: string | null;
  ocr_confidence: number | null;
  source: FieldSource;
  checks: string[];
}

export interface CheckOut {
  name: string;
  kind: RuleKind;
  status: CheckStatus;
  blocking: boolean;
  message: string;
  reason: ReviewReason | null;
  field_paths: string[];
  expected: unknown;
}

export interface ExtractionOut {
  id: string;
  doc_type: string;
  schema_version: number;
  pipeline: PipelineName;
  classification: Classification;
  data: Record<string, unknown>;
  valid: boolean;
  validation_errors: string[];
  warnings: string[];
  dropped: DroppedValue[];
  fields: FieldOut[];
  checks: CheckOut[];
  cost_usd: number;
  seconds: number;
  created_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  pages: PageSummary[];
  extraction: ExtractionOut | null;
  review_item_id: string | null;
  original_url: string;
}

export interface EventOut {
  id: string;
  kind: string;
  message: string;
  data: Record<string, unknown>;
  duration_ms: number | null;
  actor_email: string | null;
  created_at: string;
}

export interface ReprocessRequest {
  pipeline?: PipelineName | null;
}

export interface SendToReviewRequest {
  note?: string;
}

// ---------------- pipeline view ----------------

export type InFlightStatus = "queued" | "reading" | "classifying" | "extracting" | "verifying";

export interface PipelineCard {
  document_id: string;
  filename: string;
  status: DocumentStatus;
  page_count: number | null;
  pages_read: number;
  since: string;
}

export interface PipelineToday {
  pages: number;
  text_pages: number;
  ocr_pages: number;
  vlm_pages: number;
  retries: number;
  median_seconds: number | null;
  done: number;
  needs_review: number;
  failed: number;
}

export interface PipelineView {
  columns: Partial<Record<InFlightStatus, PipelineCard[]>>;
  today: PipelineToday;
  vlm_available: boolean;
}

// ---------------- cases ----------------

export type CaseKind = "insurance_claim" | "invoice_batch";

export interface CaseCreate {
  kind?: CaseKind;
  title: string;
}

export interface CaseCheckOut {
  name: string;
  status: CheckStatus;
  blocking: boolean;
  message: string;
  reason: ReviewReason | null;
  field_paths: string[];
}

export interface CaseSummary {
  id: string;
  kind: string;
  title: string;
  status: "open" | "needs_review" | "done";
  documents: number;
  pages: number;
  checks_passed: number;
  checks_failed: number;
  created_at: string;
  updated_at: string;
}

export interface CaseDetail extends CaseSummary {
  items: DocumentSummary[];
  checks: CaseCheckOut[];
  facts: Record<string, unknown>;
}

// ---------------- review ----------------

export type ReviewStatus = "open" | "approved" | "corrected" | "rejected";

export interface ReviewItemOut {
  id: string;
  document_id: string | null;
  case_id: string | null;
  title: string;
  subtitle: string;
  reasons: ReviewReason[];
  status: ReviewStatus;
  assigned_to: UserOut | null;
  note: string;
  created_at: string;
  closed_at: string | null;
}

export interface ReviewCounts {
  all: number;
  by_reason: Record<string, number>;
}

export interface ReviewPage {
  items: ReviewItemOut[];
  counts: ReviewCounts;
  next_cursor: string | null;
}

export interface ReviewItemDetail extends ReviewItemOut {
  document: DocumentDetail | null;
  case: CaseDetail | null;
  failed_checks: CheckOut[];
}

export interface CorrectionIn {
  path: string;
  value: unknown;
}

export interface ReviewDecision {
  action: "approve" | "correct" | "reject";
  corrections?: CorrectionIn[];
  note?: string;
}

export interface AssignRequest {
  user_id: string | null;
}

// ---------------- ask ----------------

export interface AskRequest {
  question: string;
  case_id?: string | null;
  document_ids?: string[] | null;
  doc_type?: string | null;
  mode?: SearchMode;
  k?: number;
}

export interface SearchModesOut {
  available: SearchMode[];
  default: SearchMode;
}

// ---------------- schemas ----------------

export interface SchemaSummary {
  id: string;
  doc_type: string;
  title: string;
  version: number;
  fields: number;
  is_template: boolean;
  is_active: boolean;
  created_at: string;
}

export interface SchemaOut extends SchemaSummary {
  definition: DocSchema;
  json_schema: Record<string, unknown>;
  versions: number[];
}

export interface SchemaCreate {
  definition: DocSchema;
}

// ---------------- rules ----------------

export interface RuleCheckInfo {
  check: string;
  kind: RuleKind;
  title: string;
  description: string;
  params_schema: Record<string, unknown>;
  doc_types: string[];
}

export interface RuleOut {
  id: string;
  doc_type: string;
  name: string;
  kind: RuleKind;
  check: string;
  params: Record<string, unknown>;
  blocking: boolean;
  enabled: boolean;
  description: string;
  updated_at: string;
}

export interface RuleIn {
  doc_type: string;
  name: string;
  check: string;
  params?: Record<string, unknown>;
  blocking?: boolean;
  enabled?: boolean;
  description?: string;
}

export interface RuleTestRequest {
  rule: RuleIn;
  limit?: number;
}

export interface RuleTestExample {
  document_id: string;
  filename: string;
  message: string;
}

export interface RuleTestResult {
  documents_tested: number;
  would_fail: number;
  newly_to_review: number;
  review_rate_before: number;
  review_rate_after: number;
  examples: RuleTestExample[];
}

// ---------------- evals ----------------

export interface EvalMetrics {
  field_accuracy: number | null;
  exact_match: number | null;
  precision: number | null;
  recall: number | null;
  table_accuracy: number | null;
  json_validity: number | null;
  error_catch_rate: number | null;
  false_review_rate: number | null;
  review_rate: number | null;
  recall_at_1: number | null;
  recall_at_5: number | null;
  recall_at_10: number | null;
  citation_accuracy: number | null;
  latency_p50_s: number | null;
  latency_p95_s: number | null;
  cost_per_doc_usd: number | null;
}

export interface EvalRunOut {
  id: string;
  dataset: string;
  pipeline: string;
  status: "queued" | "running" | "done" | "failed";
  synthetic: boolean;
  documents: number;
  metrics: EvalMetrics;
  per_field: Record<string, number>;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export type EvalDataset = "invoices-synthetic" | "claims-synthetic" | "questions-synthetic";
export type EvalPipeline = "A" | "B" | "C" | "D" | "E-keyword" | "E-hybrid" | "E-hybrid-rerank";

export interface EvalRunRequest {
  dataset?: EvalDataset;
  pipeline?: EvalPipeline;
  limit?: number | null;
}

export interface CorrectionsSummary {
  fields: number;
  documents: number;
}

// ---------------- analytics ----------------

export interface AnalyticsDay {
  day: string;
  processed: number;
  to_review: number;
}

export interface ReasonShare {
  reason: string;
  count: number;
  share: number;
}

export interface TypeStats {
  doc_type: string;
  documents: number;
  straight_through: number;
  p50_seconds: number | null;
  p95_seconds: number | null;
  cost_per_doc_usd: number;
}

export interface Analytics {
  days: number;
  documents: number;
  straight_through_rate: number | null;
  review_rate: number | null;
  median_seconds: number | null;
  p95_seconds: number | null;
  per_day: AnalyticsDay[];
  reasons: ReasonShare[];
  by_type: TypeStats[];
  strategies: Partial<Record<Strategy, number>>;
}

// ---------------- integrations ----------------

export interface ApiKeyOut {
  id: string;
  name: string;
  display: string;
  role: Role;
  created_by: string | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyCreate {
  name: string;
  role?: "admin" | "reviewer" | "viewer";
}

export interface ApiKeyCreated extends ApiKeyOut {
  key: string;
}

export interface WebhookOut {
  id: string;
  url: string;
  events: WebhookEvent[];
  enabled: boolean;
  created_at: string;
  last_status: "ok" | "failed" | "pending" | null;
  failed_recent: number;
}

export interface WebhookCreate {
  url: string;
  events: WebhookEvent[];
}

export interface WebhookUpdate {
  events?: WebhookEvent[] | null;
  enabled?: boolean | null;
}

export interface WebhookCreated extends WebhookOut {
  secret: string;
}

export interface WebhookDeliveryOut {
  id: string;
  event: string;
  status: "pending" | "ok" | "failed";
  attempts: number;
  response_code: number | null;
  error: string | null;
  created_at: string;
  delivered_at: string | null;
}

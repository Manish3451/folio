# Folio architecture

One sentence: Folio turns uploaded PDFs and images into schema JSON, keeps proof (page, box, quote) for every value,
checks the result with plain code, and sends anything doubtful to a person.

## 1. The whole system

```
 browser (React, frontend/)        API client (fol_live_ key)
        │  Authorization: Bearer <Supabase JWT | API key>   (dev: X-Dev-User)   X-Org-Id
        ▼
 ┌──────────────── FastAPI app (backend/app/main.py) ─────────────────┐
 │ api/routes/*  ──▶ services/*  ──▶ repositories/*  ──▶ Postgres      │
 │   (HTTP only)     (business rules)  (SQL, org-filtered)  (+ RLS)    │
 │ POST /v1/documents: store original ─▶ row + job ─▶ 202 in < 1 s    │
 └───────────────┬────────────────────────────────────────────────────┘
                 │ JobDispatcher.notify(job)  (inline thread locally, Modal .spawn() in production)
                 ▼
 ┌──────────────── worker (backend/app/worker, app/pipeline) ─────────┐
 │ claim job (FOR UPDATE SKIP LOCKED) ─▶ run stages, each saved:       │
 │   read ─▶ classify ─▶ extract ─▶ verify ─▶ index ─▶ finalize       │
 │   docai/   docai/      docai/     verify/   rag/     review item,   │
 │                                                     usage, webhooks │
 │ crash? retry with backoff, skipping stages whose output is saved    │
 └────────────────────────────────────────────────────────────────────┘
```

## 2. Folder map (backend/app)

| folder | what lives there | depends on |
|---|---|---|
| `core/config.py` | every setting, read from env; safe defaults (paid providers off) | nothing |
| `domain/` | plain Pydantic types every part shares: `ParsedDoc`, `DocSchema`, `ExtractionResult`, `CheckResult`, `Answer` | nothing |
| `ports/` | the interfaces: OCR, LLM, VLM, embeddings, reranker, storage, auth, job dispatcher; `CostMeter` | domain |
| `providers/` | adapters for those ports: RapidOCR, OpenAI-compatible LLM/VLM (paid, off), FastEmbed (free), cross-encoder | ports |
| `docai/` | reading pages (strategy router), tables, classification, schema-driven extraction, templates | domain, ports |
| `verify/` | the verification engine: a registry of small check functions, rule catalog, cross-document case checks | domain |
| `rag/` | chunking, indexing, keyword + vector search, fusion, rerank, ask with checked citations | domain, ports, db |
| `db/` | SQLAlchemy models and the RLS-aware session | core |
| `repositories/` | SQL queries per aggregate, always filtered by org | db |
| `services/` | the use cases the API offers (upload, review, rules dry run, analytics, webhooks...) | repositories, docai, verify, rag |
| `pipeline/` | the stages and the runner that saves each stage with its event | services' building blocks |
| `worker/` | the jobs-table queue, retries, dispatchers, entry points for Modal | pipeline |
| `api/` | FastAPI routes and dependencies (who is calling, which org, which role) | services |
| `schemas/api.py` | every request/response body (the frontend mirrors it in `frontend/src/api/types.ts`) | domain |
| `evals/` | scoring pipelines on the SYNTHETIC datasets made by `backend/eval/generate.py` | docai, verify, rag |

The rule that keeps this clean: arrows only point down the table. `docai/` and `verify/` never import the database,
so they are pure functions you can test with a file and nothing else.

## 3. Ports and adapters

```
 pipeline ──needs──▶ OCRPort        ◀── RapidOCRAdapter          free, default
                     VLMPort        ◀── OpenAICompatibleVLM      paid, off unless key + cap + org switch
                     LLMPort        ◀── OpenAICompatibleLLM      paid, same rule
                     EmbeddingPort  ◀── FastEmbedAdapter         free (bge-small, 384 dims)  / OpenAIEmbeddings (paid)
                     RerankerPort   ◀── cross-encoder (free, local)  / LexicalReranker (fallback)
                     StoragePort    ◀── LocalDiskStorage / SupabaseStorage
                     AuthPort       ◀── DevAuth / SupabaseJWTAuth
                     JobDispatcher  ◀── InlineDispatcher / ModalDispatcher
```

Every paid adapter goes through a `CostMeter` with a hard dollar cap. Cap 0 (the default) means no paid call can run.
`providers/factory.py` returns `None` for a paid provider unless the server has the key, the cap is above 0, and
the org switched it on; the pipeline then simply uses the free path.

## 4. The per-page strategy router (`docai/reader.py`)

```
 page ─▶ real text layer?  yes ─▶ "text"   exact glyph boxes, free
          │ no
          ▼
        render + RapidOCR with layout (boxes, tilt fix, rows) ─▶ "ocr"
          │ poor? (mean confidence < 0.6, < 20 chars, > 30% low lines)
          ▼ yes
        VLM allowed? yes ─▶ "vlm" (this page only)    no ─▶ keep OCR, low_quality = true
```

The choice and a readable reason are saved per page (`pages.strategy`, `pages.strategy_reason`) and shown in the
pipeline view and the document viewer.

## 5. Extraction with proof (`docai/extract.py`)

A `DocSchema` (stored in the `schemas` table, edited in the UI) lists fields with a type, label hints and a
description. Extraction is rules first: label rules find "Total due 1,690.20", the table reader finds line items.
Every value gets `Evidence(page, box, quote)`. A value whose quote is not on its page, or does not hold the value,
is moved to `dropped`. With a paid LLM switched on, the model only fills fields the rules missed, and its answers go
through the same quote check.

## 6. Verification (`verify/`)

AI reads, code decides. Each rule row (`rules` table) names a check from the registry plus params. Checks are small
pure functions returning `CheckResult(status, blocking, message, reason, expected)`.

| kind | examples |
|---|---|
| schema / required | JSON validates; invoice_number, vendor_name, issue_date, total present |
| arithmetic | sum(line amounts) = subtotal; subtotal + tax = total; qty x price = amount |
| evidence | every quote is on its page and holds its value |
| confidence | required fields >= 0.8; fields on low-quality pages |
| business | duplicate invoice, dates not in the future, due >= issue, approved vendor, amount limit, pattern, range |
| cross-document (cases) | same policy number, claimant matches, incident inside policy period, claimed = invoices, within limit |

`decide()`: done only when every blocking check passed; otherwise needs_review with reason labels
(arithmetic, missing field, low confidence, unknown type, ...), which the review queue groups by.

## 7. Search and ask (`rag/`)

```
 ParsedDoc ─▶ chunk_document (by page and heading; tables and a "fields" chunk on their own)
          ─▶ chunks table: tsv (generated tsvector, GIN index) + embedding vector(384) (HNSW cosine index)
 question ─▶ keyword (websearch_to_tsquery + ts_rank_cd)   ┐
          ─▶ vector (embedding <=> query), when embeddings on├─▶ reciprocal rank fusion ─▶ rerank (optional)
          ─▶ answer: extractive (free) or LLM-drafted (paid); every citation's quote must be on its page
```

## 8. Multi-tenancy: two locks

1. Every repository query filters by `org_id`.
2. Row Level Security: each org transaction runs `SET LOCAL ROLE folio_app` (a role without BYPASSRLS) and sets
   `app.org_id`; the policies in `migrations/versions/0001_initial_schema.py` compare every row with it. A bug in
   a query can not leak another org's rows (tested in `tests/test_db_rls.py` and the API isolation tests).

The worker claims jobs in a system session (the queue spans orgs) and then processes each job in an org session.

## 9. Reliability

- Upload is idempotent: same `Idempotency-Key` in the org returns the same document; same content (sha256) within
  24 h is flagged as a duplicate and not processed again.
- Each stage saves its output and its event in one transaction; a retry skips finished stages, so it never pays twice.
- Jobs retry with exponential backoff up to `JOB_MAX_ATTEMPTS`, then the document is `failed` with a readable error.
  Permanent errors (password-protected file) fail at once. A sweep picks up stuck jobs.
- Webhooks are signed: `X-Folio-Signature: t=<unix>,v1=hmac_sha256(secret, "<t>.<body>")`, retried with backoff.

## 10. Frontend (`frontend/`)

React 19 + Vite + TypeScript + Tailwind 4 with the Coral tokens from `design/mockups/tokens.css`.
`src/api/` (typed client + one hooks module per resource, TanStack Query), `src/auth/` (Supabase or dev sign-in),
`src/components/` (UI primitives, `PageViewer` drawing evidence boxes over the rendered page), `src/layouts/`
(public site, app shell), `src/pages/` (one file per route). `npm run build` writes into `backend/static`, which
FastAPI serves with a single-page-app fallback.

## 11. Deploy

See [DEPLOY.md](DEPLOY.md): Modal app `folio` (web, `process_job`, `sweep`, `migrate`) + Supabase (Postgres with
pgvector, Auth, Storage). The `Dockerfile` builds the same app for any container host and for CI.

# Folio: the plan (Milestone 0)

Folio (working name) reads business documents, turns them into checked JSON, shows the proof for every value, and sends anything doubtful to a person. This file is the plan only: nothing here is built yet.

Rules that hold everywhere:
- **Free by default.** Every paid service (LLM, vision LLM, embeddings, Azure Document Intelligence, LLMWhisperer) sits behind a provider interface and is OFF until switched on. The free local path (pypdf, RapidOCR, label rules, BM25) always works.
- **AI reads, code decides.** Models read pages and propose values; plain code checks them (schema, arithmetic, quotes, rules). The same idea that runs Continuity.
- **No value without proof.** Every extracted value carries page + bounding box + quote. A value whose quote is not on the page is thrown away.
- **Labelled numbers.** Every eval number says SYNTHETIC or REAL. Every target says TARGET.

Paid steps are marked **[PAID, needs your OK]**.

---

## 1. The whole system in one picture

```
                    ┌──────────────────────── Supabase ─────────────────────────┐
  browser (React)   │  Auth (sign up / log in)   Postgres + pgvector   Storage  │
  or API client     │  JWT ──┐                   (all tables, RLS)     (files)  │
        │           └────────┼──────────────────────▲──────────────────▲───────┘
        │ HTTPS + JWT        │ verify               │ SQL              │ put / get
        ▼                    │                      │                  │
  ┌───────────── Modal: folio-api (FastAPI, CPU) ───┴──────────────────┴──┐
  │ POST /v1/documents ─▶ save original ─▶ row status=queued ─▶ return id │  < 1 s
  │                       (idempotency key)          │                    │
  └──────────────────────────────────────────────────┼────────────────────┘
                                                     │ spawn job (Modal queue)
                                                     ▼
  ┌───────────── Modal: folio-worker (CPU, RapidOCR inside) ──────────────┐
  │ 1 ingest ─▶ 2 read pages ─▶ 3 classify ─▶ 4 extract ─▶ 6 verify       │
  │             (router per page)  ("unknown" ok)  (schema+evidence)  │   │
  │                          5 chunk + embed (for search / ask)       │   │
  │                                                                   ▼   │
  │                                     all checks pass?  yes ─▶ status=done
  │                                                       no  ─▶ 7 review queue
  └───────────────────────────────────────────────────────────────────────┘
                                   │
   7 human review: approve / correct / reject ─▶ corrections table ─▶ 8 evals
```

Two Modal apps, one Supabase project. The API never does slow work: it saves the file, writes a row and hands a job to the worker.

---

## 2. The 8 modules

| # | module | what it does (plain words) | input ─▶ output | free path | paid option |
|---|---|---|---|---|---|
| 1 | **Ingestion** | takes the upload, stores the original, stops duplicates, queues the job | file ─▶ `document_id`, `status=queued` | Supabase Storage + Modal queue | none |
| 2 | **OCR / layout** | reads each page with the right tool (see § 3) | file ─▶ `ParsedDoc` (pages ▶ lines with text, box, confidence) | pypdf, RapidOCR | vision LLM, Azure DI Layout, LLMWhisperer |
| 3 | **Classification** | names the document type, or says "unknown" | `ParsedDoc` ─▶ `{type, confidence}` | keyword scores | LLM when keywords are unsure |
| 4 | **Structured extraction** | fills the schema for that type | `ParsedDoc` + schema ─▶ JSON + per-field evidence | label rules + table reader | LLM / VLM structured output |
| 5 | **RAG / evidence** | cuts pages into chunks, indexes them, answers questions with citations | chunks ─▶ answer + cited pages | BM25 in Postgres full-text | embeddings (pgvector), reranker, LLM answer |
| 6 | **Verification engine** | independent checks on every result | JSON ─▶ list of check results (pass / fail / warn) | all of it is plain code | none (code only) |
| 7 | **Human review** | queue of doubtful items, approve / correct / reject | failed checks ─▶ decisions + corrections | built in | none |
| 8 | **Evaluation** | scores pipelines against ground truth | documents + answer key ─▶ metrics table | runs on free path | paid pipelines compared **[PAID]** |

### 6 in detail: the checks (each is a small function, like Continuity's `rules.py`)

```
 check                 example                                     on fail
 schema                JSON validates against the Pydantic model   review: "schema"
 required fields       invoice_number, vendor, total present       review: "missing field"
 arithmetic            sum(lines) = subtotal; subtotal + tax = total   review: "arithmetic"
 source evidence       quote is really on that page, and holds the value   value dropped
 confidence            OCR line confidence >= 0.5, field conf >= 0.8   review: "low confidence"
 cross-document        claim form policy no. = policy policy no.   review: "mismatch"
 business rules        invoice date not in the future; due >= issue;   review: rule name
                       vendor on the approved list (per org)
```

A document is **done** only when every blocking check passes. Otherwise it is **needs_review** with the list of reasons. Never a silent guess.

---

## 3. The per-page strategy router

Not every page needs the expensive tool. The router looks at each page and picks the cheapest one that will work, then checks the result and escalates if it was poor.

```
 page
  │ has a text layer with real words?  ── yes ─▶ PLAIN TEXT (pypdf)                 free, exact
  │ no
  ▼
 OCR WITH LAYOUT (RapidOCR: boxes, rows, tilt fix)                                free, local
  │ poor_reason(page)?   mean confidence < 0.6, < 20 chars, or > 30% low lines
  │ no ─▶ keep OCR
  │ yes
  ▼
 VISION LLM on this page only (handwriting, stamps, photos)            [PAID, off by default]
  │ VLM off? ─▶ keep OCR, mark page "low quality" ─▶ its fields go to review
```

- The decision and the reason are saved per page (`pages.strategy`, `pages.strategy_reason`), and shown in the pipeline view, so a CTO can see *why* page 3 went to the VLM.
- Continuity's router also learns which parser succeeds per file type (`router.py`, the Toolwise idea). Folio keeps that stats table per org.

---

## 4. What is reused from Continuity (copy and adapt, never edit Continuity)

Source: `/Users/manish/ai-projects/projects/07-continuity/backend/`

| Continuity file | what it gives Folio | change needed |
|---|---|---|
| `app/extraction/parsed.py` | `ParsedDoc`, `Page`, `Line`, `Box`, `Table`: the one shape every reader returns | add `strategy` per page, page width/height |
| `app/extraction/parsers.py` | file-type sniffing, pypdf reader, fallback chain, `drop_cover_page` | drop freight-only bits; PDF/PNG/JPEG first |
| `app/extraction/ocr.py` | RapidOCR: render, tilt estimate, straighten boxes, group into rows, `poor_reason()` | none; this becomes module 2 almost as is |
| `app/extraction/vlm.py` | vision LLM page reader, 5 pages per call, off unless switched on | move behind the provider interface |
| `app/extraction/router.py` | learning parser order (stats per file type) | store stats in Postgres per org |
| `app/extraction/chunking.py` | text / token / VLM chunk paths, token counts | add document-aware chunks (section, table, page) for RAG |
| `app/extraction/extract.py` | `FieldSpec`, label rules, `Evidence`, `FieldValue`, `locate()` (find a quote on a page), LLM fills only missing fields | specs come from the schema editor (DB), not code; evidence gets a box |
| `app/extraction/verify.py` | "does the quote hold the value" checks for money, number, date, time, bool, text | becomes the "source evidence" check in module 6 |
| `app/extraction/scope.py` | keyword scope + LLM fallback | becomes classification with an explicit `unknown` |
| `app/extraction/clients.py` | plain httpx LLM client, `CostMeter` with a hard dollar cap, retries | becomes the provider interface base |
| `app/rules.py` | the pattern: one small pure function per rule, returns problems | same pattern for arithmetic + business rules |
| `app/auth.py` | Supabase JWT check (ES256 via JWKS, HS256 fallback) | add org membership lookup |
| `app/samples.py` + `eval/*.py` | synthetic documents with an answer key; eval runners that write a markdown report | new generator for invoices (100–200) |
| `scripts/redact.py` | redacted copies of real documents (stable placeholders) | reuse for any real invoices later |
| `scripts/check_secrets.py` | CI guard against committed secrets | copy as is |
| `modal_app.py` | Modal image built from `uv.lock`, secrets in Modal, safe-by-default | split into api + worker apps |
| `design/mockups/build.py` | idea of one Python file writing all mockup pages from shared parts | used for this milestone |

Not reused: loads, carriers, calls, follow-ups, Twilio, Earshot hand-off, audit packet.

---

## 5. Database schema (Postgres on Supabase)

Every table that holds customer data has `org_id`. That one column is what the security rules (§ 7) use.

```sql
-- who
orgs            (id uuid pk, name, plan, created_at)
memberships     (org_id → orgs, user_id → auth.users, role text check (role in ('owner','admin','reviewer','viewer')), pk(org_id,user_id))
api_keys        (id, org_id, name, key_hash, last_used_at, revoked_at)       -- store a hash, never the key

-- what we read
cases           (id, org_id, kind text, title, status, created_at)            -- e.g. one insurance claim
documents       (id, org_id, case_id null, filename, mime, bytes, sha256,
                 storage_path, status text, doc_type text, type_confidence,
                 idempotency_key, error, created_by, created_at, done_at,
                 unique(org_id, idempotency_key), index(org_id, sha256))
pages           (id, document_id, org_id, number, width, height, angle,
                 strategy text check (strategy in ('text','ocr','vlm')), strategy_reason, mean_confidence)
lines           (id, page_id, org_id, number, text, confidence, box jsonb)    -- box = {left,top,right,bottom} as 0..1

-- what we pulled out
schemas         (id, org_id null, doc_type, version, json_schema jsonb, field_specs jsonb, is_template bool)
extractions     (id, document_id, org_id, schema_id, pipeline text, data jsonb, valid bool, cost_usd, seconds, created_at)
fields          (id, extraction_id, org_id, path text, value jsonb, confidence,
                 page int, box jsonb, quote text, source text)                -- source: rules | llm | vlm | table | human
checks          (id, extraction_id, org_id, name, status text check (status in ('pass','fail','warn')),
                 blocking bool, message, field_paths text[])
rules           (id, org_id, doc_type, name, kind, params jsonb, blocking bool, enabled bool)

-- people
review_items    (id, org_id, document_id, extraction_id, reasons text[], status, assigned_to, created_at, closed_at)
corrections     (id, org_id, field_id, old_value jsonb, new_value jsonb, reason, user_id, created_at)   -- eval data

-- search
chunks          (id, org_id, document_id, page_from, page_to, kind text, text,
                 tsv tsvector generated always as (to_tsvector('english', text)) stored,
                 embedding vector(1024) null)                                 -- null until embeddings are switched on

-- running it
jobs            (id, org_id, document_id, step, status, attempts, started_at, finished_at, error)
events          (id, org_id, document_id, kind, data jsonb, created_at)      -- audit trail
webhooks        (id, org_id, url, secret_hash, events text[], enabled)
usage           (org_id, day, pages, documents, cost_usd, pk(org_id, day))
eval_runs       (id, org_id null, dataset, pipeline, metrics jsonb, synthetic bool, created_at)
```

Statuses of a document: `queued ─▶ reading ─▶ classifying ─▶ extracting ─▶ verifying ─▶ done | needs_review | failed`.

---

## 6. API list (all under `/v1`, JSON, auth = Supabase JWT or an API key)

| method + path | what it does |
|---|---|
| `POST /v1/documents` | upload one file (multipart). Header `Idempotency-Key`. Returns `202 {document_id, status:"queued"}` at once |
| `POST /v1/cases` / `POST /v1/cases/{id}/documents` | make a case, add files to it |
| `GET /v1/documents?status=&type=&cursor=` | list, filter, page |
| `GET /v1/documents/{id}` | status, type, extraction JSON, fields with evidence, checks |
| `GET /v1/documents/{id}/pages/{n}` | page image URL (signed, short-lived) + lines + boxes |
| `GET /v1/documents/{id}/events` | pipeline timeline (which step, which strategy, how long) |
| `POST /v1/documents/{id}/reprocess` | run again (e.g. after a schema change), optional `pipeline` |
| `GET /v1/cases/{id}` | case with its documents and cross-document checks |
| `GET /v1/review` / `POST /v1/review/{id}` | review queue; body `{action: approve|correct|reject, corrections:[...]}` |
| `POST /v1/ask` | `{question, case_id?, document_ids?}` ─▶ answer + citations (page, quote) |
| `GET/POST/PUT /v1/schemas` | extraction templates (Pydantic-compatible JSON Schema + field specs) |
| `GET/POST/PUT /v1/rules` | verification rules per document type |
| `GET /v1/evals`, `POST /v1/evals/run` | eval runs and their metrics (free pipelines only unless paid is switched on) |
| `GET /v1/analytics?from=&to=` | volume, straight-through rate, review rate, latency |
| `GET/POST/DELETE /v1/api-keys`, `/v1/webhooks` | integrations |
| `GET /v1/health` | liveness, no auth |

Webhook `document.done` / `document.needs_review` is signed with HMAC (the receiver checks the signature).

---

## 7. Multi-tenant and auth model

```
 Supabase Auth user ──member of──▶ org (role: owner | admin | reviewer | viewer)
        │                                   │
        │ JWT (sub = user id)               │ every row has org_id
        ▼                                   ▼
 API checks the JWT (Continuity auth.py), finds the user's org, and queries with that org.
 Postgres Row Level Security is the second lock:

   create policy org_isolation on documents
     using (org_id in (select org_id from memberships where user_id = auth.uid()));
```

- **Two locks, on purpose.** The API filters by `org_id`; RLS makes Postgres refuse other orgs' rows even if the API has a bug.
- The worker uses the service key (it bypasses RLS) but only ever touches the one `document_id` / `org_id` from its job.
- Files in Storage live at `orgs/{org_id}/documents/{document_id}/original.pdf`; a Storage policy checks the first folder is the user's org. The browser gets short-lived signed URLs only.
- API keys are per org, shown once, stored as a hash.
- Roles: viewers read, reviewers approve and correct, admins edit schemas, rules, keys; owners do billing and team.
- Sign up, log in and "forgot password" are Supabase Auth email + password (Google login optional later). No accounts are created in Milestone 0.

---

## 8. Async ingestion and idempotency (the "production-grade" part)

```
 client ── POST /v1/documents (Idempotency-Key: abc) ──▶ API
   API: key "abc" already in this org?  yes ─▶ return the SAME document_id (no new job)
        same sha256 in this org in the last 24h? ─▶ return it, flagged duplicate
        no ─▶ put file in Storage ─▶ insert row status=queued ─▶ spawn worker job ─▶ 202
 worker: each step writes its result + an event; a crash retries the job (max 3) from the
         first step that has no saved result, so a retry never doubles cost
 client: polls GET /v1/documents/{id}, or gets the webhook
```

---

## 9. Evaluation plan

**Dataset.** 150 SYNTHETIC invoices first, generated by a script (like Continuity's `samples.py`): 6 layouts, as clean PDF, office scan (tilt, dust) and phone photo; 15% with a planted error (wrong total, missing tax id, future date) so the checks have something to catch. The answer key is the generator's own data. Then about 50 SYNTHETIC claim cases (5–7 documents each). Real documents only after redaction (`scripts/redact.py`) and your OK, and labelled REAL.

**Metrics.** field accuracy, exact match per document, precision / recall per field (did we fill it when it was there, was it right), table (line item) accuracy, JSON validity, retrieval Recall@K, citation accuracy (does the cited page hold the answer), review rate, error catch rate (planted errors caught), latency p50 / p95, cost per document.

**Pipelines compared (same documents, same answer key).**

| pipeline | cost |
|---|---|
| A. OCR only (RapidOCR + label rules) | free |
| B. OCR + LLM (LLM fills fields rules missed) | **[PAID, needs your OK]** |
| C. VLM + LLM (page images straight to a vision model) | **[PAID, needs your OK]** |
| D. OCR + VLM on poor pages + validation (the router) | **[PAID, needs your OK]** |
| E. Ask: BM25 only vs hybrid (BM25 + embeddings) vs hybrid + rerank | BM25 free; others **[PAID]** |

**TARGETS (not results):** field accuracy ≥ 95% on clean PDFs, ≥ 90% on scans; JSON validity 100%; planted-error catch rate ≥ 95%; Recall@5 ≥ 0.9; citation accuracy ≥ 95%; p50 latency < 20 s per invoice; cost < $0.02 per invoice on pipeline D. The mockups' evaluation page shows SAMPLE numbers only.

---

## 10. Build plan (small milestones, each 1 day or less; stop and explain after each)

Owners are BUILD sub-agents: **BE** = backend/ingestion, **DA** = document AI/extraction, **RV** = RAG/verification, **FE** = frontend, **EV** = evals.

| # | milestone | owner | done means | cost |
|---|---|---|---|---|
| M0 ✅ | plan + mockups (this) | lead | SCOPE, PLAN, mockups, LEARN draft | free |
| M1 | skeleton: FastAPI app, uv, ruff, pytest, CI, `check_secrets.py` | BE | `/v1/health` green in CI | free |
| M2 | copy Continuity readers: `parsed`, `parsers`, `ocr` + page router with saved reason | DA | 3 sample files read; router picks text/ocr correctly in tests | free |
| M3 | invoice schema (Pydantic) + label-rule extraction + `locate()` evidence with boxes | DA | sample invoice ─▶ valid JSON, every field has page+box+quote | free |
| M4 | verification engine: schema, required, arithmetic, evidence, confidence, 3 business rules | RV | planted wrong total ─▶ needs_review "arithmetic" | free |
| M5 | synthetic invoice generator (150) + eval runner, pipeline A | EV | `uv run python -m eval.run --pipeline A` writes EVAL report | free |
| M6 | local async: SQLite-or-Postgres rows, background job, idempotency key, statuses | BE | done-means checks 1–3 in SCOPE pass locally | free |
| M7 | frontend 1: inbox, upload, document viewer with boxes | FE | upload in browser ─▶ see boxes and checks | free |
| M8 | frontend 2: review queue, approve/correct/reject ─▶ corrections table | FE | a correction shows up in eval data | free |
| M9 | provider interface + LLM / VLM adapters behind flags, cost cap | DA | tests use fakes; nothing paid runs | free |
| M10 | paid evals: pipelines B, C, D on 150 SYNTHETIC invoices | EV | comparison table with real measured numbers | **[PAID, needs your OK]** (~$1–3, cap set first) |
| M11 | Supabase: schema + RLS + Storage + Auth sign up/log in; two-org isolation test | BE | user of org A cannot read org B (test) | free tier; **needs your account** |
| M12 | Modal: api + worker apps, Supabase secrets in Modal | BE | upload on the public URL returns 202 and finishes | **[DEPLOY, needs your OK]** |
| M13 | chunks + BM25 search + ask with citations (free path) | RV | question on sample invoices ─▶ cited page | free |
| M14 | embeddings + rerank + Recall@K / citation evals | RV, EV | E comparison table | **[PAID, needs your OK]** |
| M15 | cases: claim generator, case view, cross-document checks | DA, RV, FE | mismatched policy no. caught | free (paid eval optional) |
| M16 | schema + rule editors, analytics, API keys, webhooks | FE, BE | edit a rule ─▶ reprocess ─▶ new result | free |
| M17 | write-up: README results, ARCHITECTURE, case-study blog | lead | CTO-ready case study | free |

Sprint shape: M1–M6 = sprint 1 (the core loop, free), M7–M10 = sprint 2, M11–M14 = sprint 3, M15–M17 = sprint 4.

---

## 11. Open questions for you

1. **Name.** "Folio" is a working name. Keep it?
2. **Paid providers.** Which LLM/VLM for pipelines B–D (OpenRouter like Continuity, so one key)? Which embeddings (e.g. a 1024-dim model)? Azure DI and LLMWhisperer need their own accounts: include them in the comparison or not?
3. **Supabase project.** A new project for Folio, or share Earshot's (Continuity shares it)? A new one is cleaner for RLS demos.
4. **Real documents.** Do you have any real invoices you may use (redacted)? Without them every number stays SYNTHETIC.
5. **Pricing page.** The mockup shows sample tiers. Do you want prices at all in the case study, or "contact us"?
6. **Public repo?** For CTO outreach a public repo helps; it needs the secrets check and a SYNTHETIC-only data folder.

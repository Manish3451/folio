# Folio

**Document intelligence with proof for every value.** Folio reads PDFs, scans and photos, turns them into schema JSON,
keeps the page, box and quote behind every value, checks the result with plain code, and sends anything doubtful to
a person. Corrections become eval data.

```
 upload ─▶ 202 + job ─▶ read each page ─▶ classify ─▶ extract ─▶ verify ─▶ done
 (< 0.1 s)              text / OCR / VLM   (or unknown)  JSON +    code       │
                        (router per page)                evidence  checks     └─▶ review ─▶ corrections ─▶ evals
```

Status: full product built and tested locally on 2026-12-24, deploy-ready for Modal + Supabase (not deployed yet).
Every number below is MEASURED on SYNTHETIC data (made by `backend/eval/generate.py`); no real customer documents.

## What you can do in it

| page | what it does |
|---|---|
| Documents | everything uploaded, live status, filters, search by file, vendor or number |
| Upload | single files or a whole case; duplicates and retries are safe (content hash + Idempotency-Key) |
| Pipeline | live work queue, and for each document which reader read each page and why |
| Document viewer | the page image with a box over every extracted value; fields, quotes, confidence, checks |
| Review queue | documents a check stopped, grouped by reason; correct, approve or reject; every change is saved |
| Cases | claim packets (claim form, policy, invoices, medical report) with cross-document checks |
| Ask | questions across documents; every sentence cites a page, and the citation is checked |
| Schemas / Rules | define document types and fields, and the checks that run on them, without code |
| Evaluations / Analytics | pipeline scores on the synthetic set; volume, straight-through rate, latency |
| API keys and webhooks / Settings | org API keys, signed webhooks, team and roles, usage, which providers may spend money |

Everything is free by default: text layer, RapidOCR, label rules, keyword + local-embedding search. LLM, vision
model and paid embeddings are built behind interfaces and stay off until a key, a spending cap and an org switch say otherwise.

## Results (SYNTHETIC, free pipeline A, no model)

| measured (SYNTHETIC) | invoices: 150 + 5 letters + 1 locked PDF | claims: 20 packets, 88 docs | TARGET (docs/PLAN.md §9) |
|---|---|---|---|
| field accuracy | 98.0% (clean 100%, scan 95.4%, photo 98.5%) | 96.8% | ≥ 95% clean, ≥ 90% scans |
| planted errors caught | 100% (22 / 22) | 100% (10 / 10) | ≥ 95% |
| clean documents sent to review | 5.5% | 0% | - |
| JSON validity | 94.7% | 98.9% | 100% (not met) |
| latency p50 / p95 per file | 1.8 s / 4.4 s | 0.03 s / 1.1 s | p50 < 20 s |
| cost per document | $0.00 | $0.00 | < $0.02 |

Search (60 SYNTHETIC questions, free): BM25 keyword Recall@5 0.95; hybrid + local rerank Recall@5 0.95 and
Recall@1 0.77. Citation accuracy 72-81%, short of the 95% target. Paid pipelines B-D were not run (they need a key
and the owner's OK). Full tables, breakdowns, failures and how to reproduce: [EVAL.md](EVAL.md).

## Run it locally

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 22+.

```bash
# 1. Postgres 16 + pgvector on port 55433
docker run -d --name folio-pg -e POSTGRES_USER=folio -e POSTGRES_PASSWORD=folio -e POSTGRES_DB=folio \
  -p 127.0.0.1:55433:5432 pgvector/pgvector:pg16
docker exec folio-pg psql -U folio -c "create database folio_test"

# 2. Backend
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.cli seed-demo --email you@example.com     # a demo org with invoice + claim templates

# 3. Frontend, built into backend/static
cd ../frontend && npm ci && npm run build && cd ../backend

# 4. Run (API, UI and the worker in one process)
uv run uvicorn app.main:app --port 8040
```

Open http://localhost:8040, sign in with the dev login as `you@example.com`, and upload a PDF.
API reference: http://localhost:8040/v1/docs. For frontend work, `cd frontend && npm run dev` (port 5190, proxies /v1).

From the API:

```bash
curl -H "X-Dev-User: you@example.com" -H "Idempotency-Key: inv-1" -F file=@invoice.pdf localhost:8040/v1/documents
# 202 {"document_id": "...", "status": "queued", ...}
curl -H "X-Dev-User: you@example.com" localhost:8040/v1/documents/<id>
```

Synthetic data and evals:

```bash
uv run python -m eval.generate --n 150 --seed 7        # invoices, claim packets, questions (SYNTHETIC)
uv run python -m eval.run --dataset invoices-synthetic --pipeline A
```

Tests and lint (CI runs the same):

```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest -q
cd frontend && npx tsc --noEmit && npm test && npm run build
```

## How it is built

- **Backend** (`backend/`): FastAPI, SQLAlchemy 2 + Alembic, Postgres + pgvector, Pydantic everywhere.
  Layers: routes ─▶ services ─▶ repositories ─▶ Postgres with Row Level Security. Document AI (`app/docai`),
  verification (`app/verify`) and search (`app/rag`) are pure modules behind ports (`app/ports`) with swappable
  adapters (`app/providers`, `app/storage`, `app/auth`). A Postgres job queue (`app/worker`) runs the pipeline
  stages (`app/pipeline`), each saved with its event so a retry never repeats paid work.
- **Frontend** (`frontend/`): React 19, Vite, TypeScript, Tailwind 4 with the Coral design tokens from
  `design/mockups/`, TanStack Query, Recharts, Supabase auth (dev login fallback).
- **Deploy**: `modal_app.py` (web + worker + sweep + migrate on Modal, CPU only), Supabase for Postgres, Auth and Storage.
  `Dockerfile` for any container host. See [docs/DEPLOY.md](docs/DEPLOY.md).

Details and diagrams: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Plan: [docs/PLAN.md](docs/PLAN.md).
Scope: [SCOPE.md](SCOPE.md). What to learn from it: [LEARN.md](LEARN.md).

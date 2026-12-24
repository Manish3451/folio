# Learn this

Two parts: Milestone 0 (the plan) and the full build. Start with the build part if you are reading the code.

## Part 1: Milestone 0, planning a document AI system

 Time: about 4 hours in total (2 h reading, 1 h videos, 1 h clicking the mockups and answering the questions).

## Concepts, most important first

1. **Evidence per field (provenance).** Every value keeps where it came from: page, bounding box, quote. If the quote is not on the page, the value is thrown away. This is what makes extraction trustworthy enough to show a CTO. Code you already own: `07-continuity/backend/app/extraction/extract.py` (`Evidence`, `locate()`) and `verify.py`.
2. **Verification is plain code, separate from the model.** The model proposes; small pure functions check (schema, arithmetic, required fields, cross-document, business rules). A failed blocking check means "needs review", never a guess. Same pattern as Continuity's `rules.py`.
3. **Async ingestion and idempotency.** Upload saves the file, writes a row and returns `202` with a `document_id`; a worker does the slow part. An `Idempotency-Key` means a retried upload returns the same document instead of a second one (and a second bill).
4. **A per-page strategy router.** Cheapest reader first (text layer, then local OCR), escalate only poor pages to a vision model, and write down why. This is where cost per document is won or lost.
5. **Multi-tenancy with Row Level Security.** Every row has `org_id`; Postgres itself refuses rows from other orgs, even if the API has a bug. Two locks, not one.
6. **Evals before claims.** A fixed synthetic dataset with an answer key, the same metrics for every pipeline, and human corrections fed back in. Targets are written as targets until measured.

```
  model reads ──▶ value + quote ──▶ code checks ──▶ pass: done
                                         └──────▶ fail: person ──▶ correction ──▶ eval set
```

## Papers (read the parts named)
- "LayoutLM: Pre-training of Text and Layout for Document Image Understanding", Xu et al., 2020: abstract and Figure 1 (why position on the page matters, not only words).
- "OCR-free Document Understanding Transformer" (Donut), Kim et al., 2022: abstract and intro (the "vision model straight from pixels" path, pipeline C in the plan).
- Optional: "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", Lewis et al., 2020: abstract and Figure 1 (the idea behind the Ask page).

## Blogs and docs
- Supabase docs, "Row Level Security" guide (how policies use `auth.uid()`).
- Stripe engineering blog, "Designing robust and predictable APIs with idempotency" (Brandur Leach).
- Modal docs, "Job queues" / spawning functions (how the API hands work to a worker).

## Videos
- Hussein Nasser (YouTube) on idempotency in APIs.
- Supabase's own YouTube channel, videos on Row Level Security.

## Insights you would not easily find
- Most cost in document AI comes from sending every page to a big model. A router that sends 1 page in 20 to the vision model changes the cost per document by 10x or more; that is why the plan saves the reason for every page.
- "Unknown" is a feature. A classifier forced to pick a type will confidently mislabel a vendor letter as an invoice; an explicit unknown class sends it to a person instead.
- Arithmetic checks catch both model mistakes and real vendor mistakes. In the review queue you cannot tell them apart, so the reason text shows both numbers and lets a person decide.
- Synthetic data is fine for engineering, if it is labelled. CTOs trust a clearly labelled synthetic eval more than a vague "95% accurate".

## Roadmap steps covered (learning/ROADMAP.md)
System design basics (queues, async jobs), databases (Postgres, RLS), evaluation. Tick them when you can answer the questions below.

## Check yourself
1. Why does `POST /v1/documents` return before the document is read? What would break if it waited?
2. A model returns `total = 2952.00` with quote "Total due (USD) 2,952.00", but subtotal + tax = 2,592.00. Which check fails, and where does the document go?
3. Tiny exercise: open `design/mockups/document.html`, click three fields, and for each one say which of the 6 checks in `docs/PLAN.md` section 2 protects it.


## Part 2: the build (how the code is organised)

Time: about 5 hours (2 h reading code with the files below open, 1.5 h papers/blogs, 1.5 h the exercise).

### Concepts, most important first
1. **Ports and adapters (hexagonal architecture).** The pipeline asks for an `OCRPort`, not for RapidOCR. Paid and free providers, local disk and Supabase Storage, dev login and Supabase login are adapters you can swap without touching the pipeline. Read `backend/app/ports/__init__.py`, then `backend/app/providers/factory.py` to see who decides which adapter is used.
2. **Layers that only point down.** `api/routes` (HTTP) -> `services` (use cases) -> `repositories` (SQL) -> database. `docai/` and `verify/` never touch the database, which is why their tests need only a file. See the folder table in `docs/ARCHITECTURE.md` section 2.
3. **A job queue in Postgres.** `SELECT ... FOR UPDATE SKIP LOCKED` lets several workers take different jobs without stepping on each other; the jobs table is the source of truth, so a lost notification is only a delay. Read `backend/app/worker/queue.py`.
4. **Stages that save as they go.** Each pipeline stage saves its output and its timeline event in one transaction; a retry skips stages that are done, so a crash never pays twice. Read the docstring of `backend/app/pipeline/stages.py`.
5. **Keyword + vector search, fused.** Postgres full-text (`tsvector`, `ts_rank_cd`) finds exact words; embeddings (pgvector) find similar meaning; reciprocal rank fusion merges the two lists by rank, not score. Read `backend/app/rag/search.py`.
6. **Signed webhooks.** The receiver recomputes `hmac_sha256(secret, timestamp + "." + body)` and rejects old timestamps, so nobody can fake or replay an event. Read `backend/app/services/webhooks.py`.

```
 route ─▶ service ─▶ repository ─▶ Postgres (RLS)        upload ─▶ job row ─▶ worker claims (SKIP LOCKED)
   │          └──▶ docai / verify / rag (pure)                       └─▶ stage ─▶ save + event ─▶ next stage
```

### Papers
- Cormack, Clarke and Buettcher, "Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods", SIGIR 2009: it is 2 pages; read all of it, the formula is one line.
- Karpukhin et al., "Dense Passage Retrieval for Open-Domain Question Answering", 2020: abstract and the results table comparing BM25 with dense retrieval (why we keep both).

### Blogs and docs
- Alistair Cockburn, "Hexagonal Architecture" (his own site): the original ports-and-adapters article.
- Martin Fowler, "Catalog of Patterns of Enterprise Application Architecture" (martinfowler.com): the Repository and Service Layer entries.
- PostgreSQL documentation, chapter "Full Text Search" (sections on `tsvector`, `ts_rank_cd`, `websearch_to_tsquery`).
- The pgvector README on GitHub (pgvector/pgvector): distance operators and HNSW indexes.

### Videos
- ArjanCodes (YouTube): videos on Python Protocols and dependency injection (the ports idea in plain Python).
- Hussein Nasser (YouTube): videos on database locking and queues in Postgres.

### Insights you would not easily find
- RLS only protects you if the app does NOT connect as the table owner or a superuser. That is why `app/db/session.py` switches to the `folio_app` role inside every transaction; without it, the policies are silently skipped.
- Fusing by rank (RRF) avoids comparing apples and oranges: a BM25 score of 12 and a cosine similarity of 0.8 mean nothing to each other, but "ranked 1st" and "ranked 3rd" do.
- An answer generator that may cite only quotes found on the page cannot invent a page number. The citation check is cheaper and stronger than asking the model to be careful.
- The free extractive answer is a feature, not a fallback: it is fast, costs nothing, and every sentence is a real quote.

### Check yourself
1. Two workers poll the jobs table at the same moment. Why do they not both process the same document? Point to the line in `backend/app/worker/queue.py`.
2. The worker crashes after "extract" saved its result. What runs on the retry, and what is skipped?
3. Tiny exercise: in `backend/app/verify/checks/business.py`, add a rule that warns when `currency` is not "USD", register it, and see it appear in `GET /v1/rules/catalog` and in the rules editor.

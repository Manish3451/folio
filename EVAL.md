# Eval (SYNTHETIC data, measured)

Every number below was measured on 2026-12-24 at git commit `4c72c34`, on SYNTHETIC documents made by
`backend/eval/generate.py` (seed 7). Every company, person and amount in them is made up. Nothing here
is real customer data, and no paid model was called. TARGETS come from [docs/PLAN.md](docs/PLAN.md) §9.
They are goals, not results. Full reports: [backend/eval/reports/](backend/eval/reports/).

## Datasets (SYNTHETIC)

| dataset | what is in it |
|---|---|
| `invoices-synthetic` | 156 files: 150 invoices, 5 vendor letters (must be "unknown"), 1 password-protected PDF. 6 layouts (classic left labels, right-aligned header, table first, two-column header, narrow receipt, boxed form). Label wordings vary ("Invoice No:", "Inv. No.", "Bill number:"...), and so do date formats, currencies, 1-8 line items and optional fields. 3 renditions, 50 each: clean text PDF, office scan (image-only PDF or PNG, tilt 0.5-3°, dust, JPEG artefacts), phone photo (perspective, tilt 1-5°, uneven light, blur, JPEG). 22 invoices (15%) carry one planted error. |
| `claims-synthetic` | 20 claim packets, 88 documents: claim form, 2-page policy, 1-2 repair or clinic invoices, medical report. Every 4th packet has a scanned invoice. 10 packets carry one planted cross-document mismatch (2 of each kind). |
| `questions-synthetic` | 60 questions (36 about invoices, 24 about claims), each with its gold file, page and answer text. The corpus is all 243 readable files above. |

The answer key is the generator's own data: we drew each page from those values, so the key is exact.

## Results vs TARGETS

| metric | invoices, A | claims, A | TARGET (PLAN §9) |
|---|---|---|---|
| Field accuracy | 98.0% (clean 100.0%, scan 95.4%, photo 98.5%) | 96.8% | ≥ 95% clean, ≥ 90% scans |
| Exact match per document | 80.0% | 71.6% | - |
| Precision (right when filled) | 99.2% | 97.1% | - |
| Recall (filled when present) | 98.7% | 99.7% | - |
| Line item cell accuracy | 98.3% | 99.2% | - |
| JSON validity | 94.7% (4 of the 8 misses are planted "missing invoice number", invalid by design) | 98.9% | 100% |
| Planted error catch rate | 100% (22/22) | 100% (10/10 case rules) | ≥ 95% |
| False review rate (clean sent to review) | 5.5% (7/128) | 0% (case rules) | - |
| Review rate | 14.0% | 2.3% of documents | - |
| Latency p50 / p95 per file | 1.82 s / 4.38 s | 0.03 s / 1.07 s | p50 < 20 s |
| Cost per document | $0.0000 | $0.0000 | < $0.02 (pipeline D) |

| search (questions-synthetic) | Recall@1 | Recall@5 | Recall@10 | Citation accuracy | answered |
|---|---|---|---|---|---|
| E-keyword (Postgres full text, BM25) | 0.63 | 0.95 | 0.97 | 73.9% | 40/60 |
| E-hybrid (+ local bge-small embeddings) | 0.45 | 0.68 | 0.70 | 80.6% | 18/60 |
| E-hybrid-rerank (+ local cross-encoder) | 0.77 | 0.95 | 0.98 | 72.5% | 42/60 |

Search rows re-measured at commit `9946e27`, after the BM25 fix described below. Before it (commit `4c72c34`,
plain `ts_rank_cd`): keyword R@5 0.47, hybrid 0.52, hybrid + rerank 0.65.
| TARGET | - | ≥ 0.90 | - | ≥ 95% | - |

All three search runs were free: the embedder and the reranker are local CPU models. A citation counts
as right only when it is verified (the quote is on the page) and points at the gold document and page.
Search scores move by about ±0.03 between runs, because chunks with tied scores are ordered by a random
chunk id.

**Not run: pipelines B (OCR + LLM), C (VLM + LLM) and D (router).** They need the user's OK and an API key
with a spending cap. Until then they refuse to start (`PaidPipelineDisabled`).

## Breakdowns (invoices, pipeline A)

| rendition | invoices | field accuracy | exact match | line item cells | clean sent to review | p50 latency |
|---|---|---|---|---|---|---|
| clean | 50 | 100.0% | 100.0% | 100.0% | 0.0% | 0.03 s |
| scan | 50 | 95.4% | 56.0% | 95.5% | 15.4% | 2.32 s |
| photo | 50 | 98.5% | 84.0% | 99.5% | 2.3% | 2.05 s |

| layout | invoices | field accuracy | exact match | line item cells | clean sent to review |
|---|---|---|---|---|---|
| classic_left | 27 | 99.7% | 81.5% | 98.9% | 0.0% |
| right_header | 27 | 98.6% | 88.9% | 99.2% | 0.0% |
| table_first | 24 | 97.1% | 79.2% | 99.1% | 4.5% |
| two_column | 24 | 99.6% | 87.5% | 99.5% | 9.5% |
| receipt | 24 | 97.3% | 62.5% | 94.3% | 5.0% |
| boxed_form | 24 | 95.4% | 79.2% | 99.0% | 14.3% |

| planted error | rule | expected effect | caught |
|---|---|---|---|
| total with two digits swapped | arithmetic.total | review, "arithmetic" | 5/5 |
| line items do not add up to the subtotal | arithmetic.lines | review, "arithmetic" | 5/5 |
| invoice number missing | required | review, "missing field" | 4/4 |
| issue date in the future | dates.not_future | warning only | 4/4 |
| due date before issue date | dates.order | warning only | 4/4 |

All 5 letters were classified "unknown" and sent to review. The locked PDF failed with "file is password protected".

## The 10 tiny test cases

| # | input (SYNTHETIC) | expected | got | pass? |
|---|---|---|---|---|
| 1 | clean text PDF invoice (doc-001.pdf) | status done, every field right | done, 13/13 fields right | pass |
| 2 | office scan invoice (doc-002.png) | status done, OCR strategy on page 1 | done, page 1 read by OCR, 13/13 fields right | pass |
| 3 | tilted phone photo invoice (doc-009.jpg) | fields right, or needs_review "low confidence" | done, 13/13 fields right | pass |
| 4 | total wrong by swapped digits (doc-003.jpg) | needs_review, reason arithmetic | needs_review [arithmetic] | pass |
| 5 | line items do not add up to subtotal (doc-006.jpg) | needs_review, reason arithmetic | needs_review [arithmetic] | pass |
| 6 | invoice number missing (doc-012.jpg) | needs_review, reason missing field | needs_review [schema, missing field] | pass |
| 7 | issue date in the future (doc-014.png) | warning dates.not_future | done, warning dates.not_future | pass |
| 8 | same file uploaded twice, same Idempotency-Key | same document_id, one job | same document_id, `idempotent_replay: true`, 1 job (API test `test_same_idempotency_key_returns_same_document_and_no_new_job`, on that test's own invoice) | pass |
| 9 | vendor letter (doc-151.pdf) | type unknown, needs_review | unknown, needs_review [unknown type] | pass |
| 10 | password-protected PDF (doc-156.pdf) | status failed, clear error | failed, password_protected: "file is password protected" | pass |

Score: **10 / 10**. Each case uses the first file of its kind in the dataset, so the choice is reproducible and not hand-picked.
Cases 1-7, 9 and 10 come from the invoice run. Case 8 is API behaviour, so it was checked by running BE's API test.

## What failed and why

- **Search: fixed ranking, citations still short of target.** The first run ranked keyword hits with plain `ts_rank_cd`, which has no IDF: a rare invoice number weighed no more than "invoice" or "total", so almost every invoice question returned the same 3 invoices (R@5 0.47). Keyword search is now BM25 (each query word weighted by how few chunks contain it, from `ts_stat`; query words tokenised exactly like the chunks, so `BL-233653` matches). R@5 is now 0.95, above the 0.90 target. Two things are still weak: (1) the small local embedding model is poor at ids and numbers, so hybrid fusion pulls good keyword hits down (R@5 0.68), and the reranker is needed to recover them; keyword alone is the better free default; (2) citation accuracy is 72-81% against a 95% target, because the free extractive answer only quotes sentences sharing words with the question and answers 40/60; an LLM-drafted answer (paid, not run) is the planned fix.
- **Scans are the hardest rendition** (95.4% field accuracy, 15.4% of clean scans sent to review). The errors come from OCR: dropped spaces ("MakebelieveCourier GmbH"), a comma read as a dot (subtotal 6,083.90 read as 60,390.00, which the arithmetic check then caught), "Septernber" (failed the evidence check), "Ciinic".
- **Boxed form scans** lose several fields at once. An empty "Currency" box takes the tax id from the next box. The vendor name becomes "NI3" or "EI". A totals box is read as an extra line item.
- **Claim forms (85.7%)**: `incident_description` is wrong on 20/20 only because the trailing full stop is dropped. The eval compares text after casefolding and squashing spaces, and it does not remove punctuation.
- **JSON validity 94.7%**: 4 misses are the planted missing invoice numbers (correct behaviour). The other 4 are boxed-form scans where a required field was not read.
- Two generator bugs were found and fixed during the build: a digit swap could move a 0 to the front of an amount, and one "clean" claim packet was over its coverage limit.

## Reproduce

```bash
cd backend && unset VIRTUAL_ENV
uv run python -m eval.generate --n 150 --seed 7                    # SYNTHETIC files -> backend/data/eval/ (not in git)
uv run python -m eval.run --dataset invoices-synthetic --pipeline A
uv run python -m eval.run --dataset claims-synthetic --pipeline A
uv run python -m eval.run --dataset questions-synthetic --pipeline E-keyword      # needs Postgres (folio-pg)
uv run python -m eval.run --dataset questions-synthetic --pipeline E-hybrid       # downloads bge-small once, free
uv run python -m eval.run --dataset questions-synthetic --pipeline E-hybrid-rerank
# add --save-db to store the run for the Evaluations page; --limit N for a quick look
TEST_DATABASE_URL=postgresql+psycopg://folio:folio@127.0.0.1:55433/folio_test_ev uv run pytest tests/evals -q
```

Latency was measured on the build laptop's CPU, with the OCR models loaded once before timing (a running worker already has them in memory).

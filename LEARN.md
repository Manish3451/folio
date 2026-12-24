# Learn this (Milestone 0: planning a document AI system)

Draft. Time: about 4 hours in total (2 h reading, 1 h videos, 1 h clicking the mockups and answering the questions).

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

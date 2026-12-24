# Scope (filled before building)

Folio (working name): document intelligence for businesses. Milestone 0 = plan + mockups only.

- **Problem:** teams that live on documents (accounts payable, insurance claims) still retype values from PDFs and scans by hand, and when an AI tool does it for them, they cannot tell which values to trust.
- **Who it is for:** a back-office team at a mid-size business (first: accounts payable with invoices; second: a claims desk with insurance claims).
- **The ONE core loop:**

```
 upload ──▶ read every page ──▶ which document? ──▶ pull out fields ──▶ check them ──▶ trusted JSON
 (PDF,       (text / OCR /        (or "unknown")     (schema JSON with     (independent       │
  PNG, JPEG)  vision, per page)                       page + box + quote)   checks)           │
                                                                                 any check fails or
                                                                                 confidence is low
                                                                                        ▼
                                                                  human review ──▶ correction saved
                                                                                  (becomes eval data)
```

  Everything else (cases, ask-with-citations, analytics, webhooks) is built around this loop, later.

- **Done means (a check anyone could run):**
  1. `POST /v1/documents` with a sample invoice returns `{document_id, status: "queued"}` in under 1 second; sending the same file again with the same `Idempotency-Key` returns the same `document_id`.
  2. A minute later `GET /v1/documents/{id}` shows `status: "done"` or `"needs_review"`, the invoice JSON that passes the Pydantic schema, and for every field: page, bounding box, quote, confidence, and the result of each check.
  3. A wrong total on a synthetic invoice (subtotal + tax does not equal total) lands in the review queue with the reason "arithmetic check failed", never as "done".
  4. The eval command scores the pipeline on the synthetic invoice set and prints field accuracy, JSON validity and cost per document. All of it runs on the free local path (no API key).

- **Out of scope (not Milestone 0, and not the first build sprint):** insurance claims and cases (second), the RAG "ask" page, billing, real customer documents, email inbox ingestion, handwriting at scale, languages other than English, SSO/SAML, on-premise installs, any paid model run without the user's OK.

- **Milestone plan:** see [docs/PLAN.md](docs/PLAN.md) § 10. Milestone 0 (this one) = this file, the plan, the clickable mockups in `design/mockups/`, and a first Learn-this draft.

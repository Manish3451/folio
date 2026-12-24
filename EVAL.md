# Eval

Nothing measured yet (Milestone 0). The first eval runs in milestone M5 (pipeline A, free).
Plan: [docs/PLAN.md](docs/PLAN.md) section 9. Dataset: invoices-synthetic-150 (SYNTHETIC).

First 10 test cases (the tiny eval, free path):

| # | input (SYNTHETIC) | expected | got | pass? |
|---|---|---|---|---|
| 1 | clean text PDF invoice | status done, all 9 fields right, 6 checks pass | | |
| 2 | same invoice as office scan | status done, OCR strategy on page 1 | | |
| 3 | same invoice as tilted phone photo | fields right or needs_review "low confidence" | | |
| 4 | total wrong by swapped digits | needs_review, reason arithmetic | | |
| 5 | line items do not add up to subtotal | needs_review, reason arithmetic | | |
| 6 | invoice number missing | needs_review, reason missing field | | |
| 7 | issue date in the future | warning dates.not_future | | |
| 8 | same file uploaded twice, same Idempotency-Key | same document_id, one job | | |
| 9 | vendor letter (not an invoice) | type unknown, needs_review | | |
| 10 | password-protected PDF | status failed, clear error | | |

Score: 0 / 10. Date / version: not run.

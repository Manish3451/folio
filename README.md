# Folio (working name)

**Problem:** back-office teams retype values from invoices and insurance claims, and cannot tell which AI-extracted values to trust.
**What it does:** reads PDFs and images, extracts schema JSON with proof (page, box, quote) for every value, checks it with plain code, and sends anything doubtful to a person.
**Status:** Milestone 0, plan and clickable mockups only. Nothing is built or deployed. All data shown is SAMPLE data, made up.

## How it works
```
 upload ─▶ store + queue ─▶ read each page ─▶ classify ─▶ extract ─▶ verify ─▶ done
 (202 at once)              text / OCR / VLM   (or unknown)  JSON +    code       │
                                                             evidence   checks    └─▶ review ─▶ corrections ─▶ evals
```
Full plan: [docs/PLAN.md](docs/PLAN.md). Scope: [SCOPE.md](SCOPE.md).

## Mockups
Open `design/mockups/index.html` in a browser (no server needed). Rebuild with `python3 design/mockups/build.py`. Screenshots are in `design/mockups/shots/`.

![Document viewer](design/mockups/shots/document.png)

## Results
None yet. Eval plan: [docs/PLAN.md](docs/PLAN.md) section 9 and [EVAL.md](EVAL.md).

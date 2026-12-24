"""Writes every Folio mockup page from shared parts (same idea as Continuity's design/mockups/build.py).

    python3 build.py        # writes *.html next to this file

    site pages (public)  ── site.css ──┐
    app pages (signed in) ── app.css ──┼── parts.css (stationery, buttons, evidence boxes) ── tokens.css + base.css
                                       │
    sheet()  one CSS-built document page; [data-ev] marks a value's evidence box

ALL companies, people, documents and numbers here are SAMPLE data, made up for the mockups.
"""

from pathlib import Path

OUT = Path(__file__).parent
SAMPLE = "Sample data: every company, person, document and number on this page is made up."

# ---------------------------------------------------------------- shared head


def doc(title, css, body, desc="", script=""):
    js = f'\n<script src="{script}"></script>' if script else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | Folio mockup</title>
<meta name="description" content="{desc or title}">
<link rel="stylesheet" href="{css}">
</head>
<body>
{body}{js}
</body>
</html>
"""


# ---------------------------------------------------------------- a document page in CSS


def invoice_sheet(sid="inv", vendor="Kestrel Office Supply", number="KOS-20431", date="02 Dec 2026",
                  due="01 Jan 2027", lines=None, subtotal="1,565.00", tax="125.20", total="1,690.20",
                  fail_total=False, labels=False, cls="stock", on=()):
    lines = lines or [("A4 paper, 80 gsm, box of 5", "40", "6.50", "260.00"),
                      ("Toner cartridge TK-88", "6", "84.00", "504.00"),
                      ("Task chair, grey", "4", "189.00", "756.00"),
                      ("Delivery", "1", "45.00", "45.00")]
    rows = "".join(
        f'<div class="row"><span>{d}</span><span class="fig">{q} x {u}</span>'
        f'<span class="fig" {"id=" + chr(34) + sid + "-l" + str(i) + chr(34) + " data-ev=" + chr(34) + "line " + str(i + 1) + chr(34) if i == 2 else ""}>{a}</span></div>'
        for i, (d, q, u, a) in enumerate(lines))
    tf = " fail" if fail_total else ""
    out = f"""<div class="sheet {cls}{' labels' if labels else ''}" role="img" aria-label="Sample invoice {number} from {vendor}, made up">
  <p class="vname" id="{sid}-vendor" data-ev="vendor">{vendor}</p>
  <div class="muted">14 Larchmont Way, Unit 3, Example City</div>
  <div class="muted">Tax ID <span id="{sid}-taxid" data-ev="tax id" class="fig">EX-55-0192</span></div>
  <div class="gap"></div>
  <div class="row"><span>Invoice</span><span id="{sid}-number" data-ev="invoice no." class="fig">{number}</span></div>
  <div class="row"><span>Issued</span><span id="{sid}-date" data-ev="issue date" class="fig">{date}</span></div>
  <div class="row"><span>Due</span><span class="fig">{due}</span></div>
  <div class="row"><span>Bill to</span><span id="{sid}-buyer" data-ev="buyer">Harbor &amp; Pine Distribution</span></div>
  <div class="gap"></div>
  {rows}
  <div class="row"><span>Subtotal</span><span id="{sid}-sub" data-ev="subtotal" class="fig">{subtotal}</span></div>
  <div class="row"><span>Tax 8%</span><span id="{sid}-tax" data-ev="tax" class="fig">{tax}</span></div>
  <div class="row total"><span>Total due (USD)</span><span id="{sid}-total" data-ev="total" class="fig{tf}">{total}</span></div>
  <div class="stampline">Pay within 30 days to account ending 4471. SAMPLE DOCUMENT, made up.</div>
</div>"""
    for k in on:
        out = out.replace(f'id="{sid}-{k}"', f'id="{sid}-{k}" data-on', 1)
    return out


# ---------------------------------------------------------------- public chrome

PUB_LINKS = [("product.html", "Product", "product"), ("use-cases.html", "Use cases", "cases"),
             ("pricing.html", "Pricing", "pricing"), ("docs.html", "Docs", "docs")]


def nav(cur=""):
    links = "".join(f'<a href="{h}"{" aria-current=" + chr(34) + "page" + chr(34) if k == cur else ""}>{t}</a>'
                    for h, t, k in PUB_LINKS)
    return f"""<header class="container nav">
  <a class="mark" href="landing.html">Folio</a>
  <nav aria-label="Main" style="display:contents">{links}<a href="login.html">Log in</a></nav>
  <a class="btn btn--card sm" href="signup.html">Start free</a>
</header>"""


FOOTER = f"""<footer class="footer"><div class="container">
  <p class="mast">Folio</p>
  <nav aria-label="Footer"><a href="product.html">Product</a><a href="use-cases.html">Use cases</a><a href="pricing.html">Pricing</a><a href="docs.html">Docs and API</a><a href="login.html">Log in</a><a href="index.html">All mockup pages</a></nav>
  <p class="note">{SAMPLE} Folio is a working name. Mockup, December 2026.</p>
</div></footer>"""


def public(name, title, cur, body, desc=""):
    (OUT / name).write_text(doc(title, "site.css", nav(cur) + "\n<main>\n" + body + "\n</main>\n" + FOOTER, desc))


# ---------------------------------------------------------------- app chrome

APP_NAV = [
    ("Work", [("inbox.html", "Documents", "inbox", "1,284"), ("upload.html", "Upload", "upload", ""),
              ("pipeline.html", "Pipeline", "pipeline", "12"), ("review.html", "Review queue", "review", "23"),
              ("case.html", "Cases", "case", "41"), ("ask.html", "Ask", "ask", "")]),
    ("Configure", [("schemas.html", "Schemas", "schemas", ""), ("rules.html", "Verification rules", "rules", "")]),
    ("Measure", [("evals.html", "Evaluations", "evals", ""), ("analytics.html", "Analytics", "analytics", "")]),
    ("Admin", [("integrations.html", "API keys and webhooks", "integrations", ""),
               ("settings.html", "Settings", "settings", "")]),
]


def side(cur):
    out = ['<aside class="side" aria-label="App"><a class="mark" href="inbox.html">Folio</a>']
    for group, items in APP_NAV:
        out.append(f"<h2>{group}</h2>")
        for h, t, k, c in items:
            ac = ' aria-current="page"' if k == cur else ""
            cnt = f'<span class="count">{c}</span>' if c else ""
            out.append(f'<a class="item" href="{h}"{ac}><span>{t}</span>{cnt}</a>')
    out.append('<p class="foot">Mockup only. <a href="index.html">All pages</a></p></aside>')
    return "".join(out)


def top():
    return """<header class="top">
  <span class="org">Harbor &amp; Pine Distribution <span>sample org</span></span>
  <span class="grow"></span>
  <label class="visually-hidden" for="q">Search documents</label>
  <input id="q" class="search" placeholder="Search documents, vendors, claim numbers">
  <span class="avatar" title="Asha Verma (made up)">AV</span>
</header>"""


def app(name, title, cur, body, script=""):
    html = (f'<div class="shell">{side(cur)}<div class="main">{top()}<main class="content">'
            f'{body}<p class="note">{SAMPLE}</p></main></div></div>')
    (OUT / name).write_text(doc(title, "app.css", html, script=script))


def head(h1, sub="", right="", crumbs=""):
    c = f'<p class="crumbs">{crumbs}</p>' if crumbs else ""
    return f'<div class="head"><div>{c}<h1>{h1}</h1>{f"<p>{sub}</p>" if sub else ""}</div><span class="grow"></span>{right}</div>'


def tag(text, kind=""):
    return f'<span class="tag {kind}">{text}</span>'


# ================================================================= PUBLIC PAGES

public("landing.html", "Document intelligence with proof", "", f"""
<section class="desk hero"><div class="container hero-grid">
  <div>
    <h1>Every value, with its proof.</h1>
    <p class="lead">Folio reads invoices and claims, checks each field, and shows its source.</p>
    <div class="actions"><a class="btn btn--ink" href="signup.html">Start free</a><a class="btn btn--card" href="document.html">See a document</a></div>
    <p class="note">The invoice on the right is a made-up sample.</p>
  </div>
  <div class="scene" aria-label="A sample invoice with a box around each extracted value">
    {invoice_sheet("hero", on=("vendor", "total", "l2"))}
    <div class="stock card">
      <span class="pressed">Verified</span>
      <p><strong>total</strong></p>
      <dl><dt>value</dt><dd class="fig">1690.20</dd><dt>page</dt><dd>1, box 0.71 to 0.92</dd><dt>quote</dt><dd>“Total due (USD) 1,690.20”</dd></dl>
      <p>Subtotal plus tax equals total. The quote is on the page.</p>
    </div>
  </div>
</div></section>

<section class="section"><div class="container split">
  <div>
    <h2>When the numbers disagree, a person decides.</h2>
    <p class="lead">Folio never guesses. A failed check sends the document to review, with the reason.</p>
  </div>
  <div class="stock flag">
    <h3>Needs review: arithmetic</h3>
    <p>Invoice ALD-5521 from Alder Freight Co.</p>
    <ol><li><span class="fig">2,400.00 + 192.00 = 2,592.00</span></li><li>The page says <span class="fig">2,952.00</span></li><li>Sent to the review queue, not to your ledger.</li></ol>
  </div>
</div></section>

<section class="section"><div class="container">
  <h2>Two desks first.</h2>
  <p class="lead">Start with a template, then edit the fields and rules to fit your work.</p>
  <div class="desks">
    <article class="stock"><h3>Invoices</h3><p>Vendor, dates, line items, tax and totals, checked against each other and your vendor list.</p><a href="use-cases.html#invoices">How invoices work</a></article>
    <article class="stock"><h3>Insurance claims</h3><p>A claim form, the policy, invoices and photos read as one case, with the coverage question answered from the policy.</p><a href="use-cases.html#claims">How claims work</a></article>
  </div>
</div></section>

<section class="section board"><div class="container split">
  <div>
    <h2>Free by default.</h2>
    <p class="lead">The local path reads text PDFs and scans with no account and no key. Paid readers are switches you turn on.</p>
  </div>
  <ul class="ruled">
    <li><strong>Plain text</strong><span>PDFs with a text layer</span>{tag("free")}</li>
    <li><strong>OCR with layout</strong><span>Scans and photos, run locally</span>{tag("free")}</li>
    <li><strong>Vision model</strong><span>Only the pages OCR reads badly</span>{tag("off until you switch it on")}</li>
    <li><strong>Embeddings and rerank</strong><span>Better search across documents</span>{tag("off until you switch it on")}</li>
  </ul>
</div></section>

<section class="section"><div class="container split">
  <div>
    <h2>One call to start.</h2>
    <p class="lead">Upload returns at once. Poll the document or take a webhook when it is done.</p>
    <div class="actions" style="margin-top:var(--space-lg)"><a class="btn btn--card" href="docs.html">Read the API</a></div>
  </div>
  <div class="stock code"><pre>curl -X POST https://api.folio.example/v1/documents \\
  -H "Authorization: Bearer $FOLIO_KEY" \\
  -H "Idempotency-Key: kos-20431" \\
  -F file=@invoice.pdf

202 Accepted
{{"document_id": "doc_7Hq2", "status": "queued"}}</pre></div>
</div></section>
""", "Folio reads business documents and proves every value.")

public("product.html", "Product", "product", f"""
<section class="page-head container">
  <h1>Eight parts, one loop.</h1>
  <p class="lead">Each document goes through the same steps. Models read; plain code checks.</p>
</section>
<section class="container" style="padding-bottom:var(--space-2xl)">
  <ul class="ruled modules">
    <li><strong>Ingestion</strong><span>Stores the original, stops duplicates, queues the job. Upload returns in under a second.</span>{tag("async")}</li>
    <li><strong>OCR and layout</strong><span>Picks plain text, OCR or a vision model for each page, and records why.</span>{tag("per page")}</li>
    <li><strong>Classification</strong><span>Names the document type, or says unknown instead of guessing.</span>{tag("unknown is allowed")}</li>
    <li><strong>Extraction</strong><span>Fills your schema as JSON. Every value keeps its page, box and quote.</span>{tag("schema JSON")}</li>
    <li><strong>Search and evidence</strong><span>Answers questions across documents, citing the pages it used.</span>{tag("hybrid search")}</li>
    <li><strong>Verification</strong><span>Schema, required fields, arithmetic, quote on the page, cross-document and business rules.</span>{tag("code, not AI")}</li>
    <li><strong>Human review</strong><span>Doubtful items wait for a person: approve, correct or reject.</span>{tag("queue")}</li>
    <li><strong>Evaluation</strong><span>Every correction becomes test data; pipelines are scored side by side.</span>{tag("measured")}</li>
  </ul>
</section>
<section class="section desk"><div class="container split">
  <div><h2>Why page 3 went to the vision model.</h2><p class="lead">The router writes down its reason for each page, so you can see what was spent and why.</p></div>
  <div class="stock code"><pre class="diagram">page 1  text layer found         ─▶ plain text   free
page 2  no text layer            ─▶ OCR          free
        mean confidence 0.91     ─▶ keep OCR
page 3  no text layer            ─▶ OCR          free
        mean confidence 0.44     ─▶ vision model (if on)
        "handwriting or stamp?"     else: review</pre></div>
</div></section>
""")

public("use-cases.html", "Use cases", "cases", f"""
<section class="page-head container">
  <h1>Invoices first, then claims.</h1>
  <p class="lead">Templates you can edit. Both run the same loop.</p>
</section>
<section class="section" id="invoices" style="padding-top:var(--space-xl)"><div class="container split">
  <div>
    <h2>Accounts payable</h2>
    <p class="lead">Vendor, invoice number, dates, line items, tax and total, with these checks:</p>
    <ul class="ruled">
      <li><strong>Arithmetic</strong><span>lines add up to the subtotal; subtotal plus tax is the total</span>{tag("blocking")}</li>
      <li><strong>Duplicates</strong><span>same vendor and number seen before</span>{tag("blocking")}</li>
      <li><strong>Dates</strong><span>not in the future; due on or after issue</span>{tag("warning")}</li>
      <li><strong>Vendor</strong><span>on your approved vendor list</span>{tag("blocking")}</li>
    </ul>
  </div>
  {invoice_sheet("uc", on=("vendor", "sub", "total"))}
</div></section>
<section class="section desk" id="claims"><div class="container split">
  <div>
    <h2>Insurance claims</h2>
    <p class="lead">A case holds the claim form, the policy, repair invoices, a medical report and photos.</p>
    <ul class="ruled">
      <li><strong>Same policy</strong><span>policy number matches across documents</span>{tag("blocking")}</li>
      <li><strong>In period</strong><span>incident date inside the policy period</span>{tag("blocking")}</li>
      <li><strong>Amounts</strong><span>claimed amount equals the invoices</span>{tag("blocking")}</li>
      <li><strong>Coverage</strong><span>answered from the policy text, with the page cited</span>{tag("needs a person")}</li>
    </ul>
  </div>
  <div class="stock flag">
    <h3>Case CLM-2026-0418</h3>
    <p>Burst pipe, kitchen. 9 documents. Made up.</p>
    <ol><li>Policy number HP-88213-B on all documents</li><li>Claimed <span class="fig">6,450.00</span>, invoices add up to <span class="fig">6,980.00</span></li><li>Sent to review: amounts differ</li></ol>
    <p style="margin-top:var(--space-md)"><a href="case.html">Open the sample case</a></p>
  </div>
</div></section>
""")

public("pricing.html", "Pricing", "pricing", f"""
<section class="page-head container">
  <h1>Pay for pages, not seats.</h1>
  <p class="lead">Sample prices for the mockup. Nothing here is decided.</p>
</section>
<section class="container" style="padding-bottom:var(--space-3xl)">
  <div class="tiers">
    <article class="stock"><h2>Local</h2><p class="price">$0 <small>forever</small></p><ul><li>Free path: text and OCR</li><li>Rules and review queue</li><li>One user</li></ul><a class="btn btn--card" href="signup.html">Start free</a></article>
    <article class="stock chosen"><h2>Team</h2><p class="price">$0.04 <small>per page, sample</small></p><ul><li>Vision model on poor pages</li><li>Hybrid search and ask</li><li>Up to 20 users, webhooks</li></ul><a class="btn btn--ink" href="signup.html">Start a team trial</a></article>
    <article class="stock"><h2>Enterprise</h2><p class="price">Talk <small>to us</small></p><ul><li>Your own model keys</li><li>Data region, SSO later</li><li>Eval reports on your documents</li></ul><a class="btn btn--card" href="signup.html">Contact</a></article>
  </div>
  <p class="note" style="margin-top:var(--space-xl)">Prices are placeholders for the mockup. See docs/PLAN.md open question 5.</p>
</section>
""")

public("docs.html", "Docs and API", "docs", f"""
<section class="page-head container">
  <h1>The API in one page.</h1>
  <p class="lead">JSON over HTTPS, signed in or with an organisation API key.</p>
</section>
<section class="container split" style="padding-bottom:var(--space-3xl)">
  <table class="api">
    <thead><tr><th>call</th><th>what it does</th></tr></thead>
    <tbody>
      <tr><td>POST /v1/documents</td><td>Upload a file. Returns 202 with document_id and status queued. Send Idempotency-Key to make retries safe.</td></tr>
      <tr><td>POST /v1/cases</td><td>Make a case, then add documents to it.</td></tr>
      <tr><td>GET /v1/documents/{{id}}</td><td>Status, type, JSON, every field with page, box, quote and checks.</td></tr>
      <tr><td>GET /v1/documents/{{id}}/events</td><td>The pipeline timeline, with the strategy chosen for each page.</td></tr>
      <tr><td>GET /v1/review</td><td>The review queue. POST a decision: approve, correct or reject.</td></tr>
      <tr><td>POST /v1/ask</td><td>A question over documents or a case. Returns an answer and citations.</td></tr>
      <tr><td>/v1/schemas, /v1/rules</td><td>Edit templates and checks.</td></tr>
      <tr><td>/v1/webhooks</td><td>document.done and document.needs_review, signed with HMAC.</td></tr>
    </tbody>
  </table>
  <div class="stock code"><pre>GET /v1/documents/doc_7Hq2

{{
  "status": "needs_review",
  "doc_type": "invoice",
  "data": {{ "total": 2952.00, ... }},
  "fields": [{{
    "path": "total",
    "value": 2952.00,
    "confidence": 0.97,
    "page": 1,
    "box": [0.71, 0.86, 0.92, 0.89],
    "quote": "Total due (USD) 2,952.00"
  }}],
  "checks": [{{
    "name": "arithmetic.total",
    "status": "fail",
    "message": "2400.00 + 192.00 = 2592.00, not 2952.00"
  }}]
}}</pre></div>
</section>
""")


def auth(name, title, h1, sub, fields, button, alt):
    f = "".join(f'<div class="field"><label for="{i}">{lab}</label><input id="{i}" type="{t}" autocomplete="{ac}">{f"<span class={chr(34)}hint{chr(34)}>{h}</span>" if h else ""}</div>'
                for i, lab, t, ac, h in fields)
    body = f"""<main class="auth desk"><form class="stock auth-card" action="inbox.html" onsubmit="return true">
  <a class="mark" href="landing.html">Folio</a>
  <h1>{h1}</h1><p>{sub}</p>
  {f}
  <button class="btn btn--ink" type="submit">{button}</button>
  <p class="alt">{alt}</p>
  <p class="note">Mockup: this form posts nowhere real. Sign-in will be Supabase Auth.</p>
</form></main>"""
    (OUT / name).write_text(doc(title, "site.css", body))


auth("signup.html", "Sign up", "Make your account", "Then create your organisation and pick a template.",
     [("name", "Your name", "text", "name", ""), ("email", "Work email", "email", "email", ""),
      ("pw", "Password", "password", "new-password", "At least 12 characters.")],
     "Create account", 'Have an account? <a href="login.html">Log in</a>')
auth("login.html", "Log in", "Log in", "Welcome back.",
     [("email", "Work email", "email", "email", ""), ("pw", "Password", "password", "current-password", "")],
     "Log in", '<a href="forgot.html">Forgot your password?</a> New here? <a href="signup.html">Sign up</a>')
auth("forgot.html", "Forgot password", "Reset your password", "We send a link to your email. It works for one hour.",
     [("email", "Work email", "email", "email", "")],
     "Send reset link", '<a href="login.html">Back to log in</a>')

# ================================================================= APP PAGES

(OUT / "onboarding.html").write_text(doc("Onboarding", "app.css", f"""<main class="onb">
  <a class="mark" href="landing.html" style="font-weight:600;font-size:var(--text-lg);text-decoration:none">Folio</a>
  <ol class="stepper"><li>1 Account</li><li aria-current="step">2 Organisation and template</li><li>3 Invite your team</li></ol>
  <div><h1>Set up your organisation</h1><p style="color:var(--color-muted);margin-top:var(--space-2xs)">Everything your team uploads belongs to this organisation. Other organisations can never see it.</p></div>
  <form class="form" action="upload.html">
    <div class="grid2">
      <div class="field"><label for="org">Organisation name</label><input id="org" value="Harbor &amp; Pine Distribution"></div>
      <div class="field"><label for="region">Data region</label><select id="region"><option>United States (east)</option><option>European Union</option></select><span class="hint">Where originals and data are stored.</span></div>
    </div>
    <fieldset style="border:0;padding:0;margin:0" class="field"><legend style="font-size:var(--text-sm);font-weight:500;margin-bottom:var(--space-xs)">Start from a template</legend>
      <div class="templates">
        <label class="stock"><input type="radio" name="t" checked><strong>Invoice</strong><span>14 fields, line items, 6 checks: arithmetic, duplicates, dates, vendor list.</span></label>
        <label class="stock"><input type="radio" name="t"><strong>Insurance claim</strong><span>A case of claim form, policy, invoices, report, photos. 5 cross-document checks.</span></label>
        <label class="stock"><input type="radio" name="t"><strong>Start blank</strong><span>Define your own document type and fields.</span></label>
      </div>
    </fieldset>
    <div style="display:flex;gap:var(--space-sm)"><button class="btn btn--ink" type="submit">Continue</button><a class="btn btn--card" href="signup.html">Back</a></div>
  </form>
  <p class="note">{SAMPLE}</p>
</main>"""))

DOCS = [
    ("KOS-20431.pdf", "Invoice", "done", "ok", "6 of 6 passed", "text", "2 min ago"),
    ("ALD-5521.pdf", "Invoice", "needs review", "fail", "arithmetic failed", "text", "4 min ago"),
    ("scan_0091.jpg", "Invoice", "needs review", "fail", "low OCR confidence", "ocr", "9 min ago"),
    ("BW-7781.pdf", "Invoice", "extracting", "", "running", "ocr", "just now"),
    ("claim_form_0418.pdf", "Claim form", "done", "ok", "case checks open", "text", "21 min ago"),
    ("policy_HP-88213-B.pdf", "Policy", "done", "ok", "4 of 4 passed", "text", "22 min ago"),
    ("IMG_2207.jpeg", "Photo", "done", "ok", "no fields", "ocr", "22 min ago"),
    ("letter_from_vendor.pdf", "Unknown", "needs review", "fail", "type unknown", "text", "1 h ago"),
    ("QEL-3302.pdf", "Invoice", "done", "ok", "6 of 6 passed", "text", "1 h ago"),
    ("MLC-118.pdf", "Invoice", "failed", "fail", "file is password protected", "", "2 h ago"),
]


def doc_rows():
    out = []
    for f, t, st, k, chk, strat, when in DOCS:
        href = "review.html" if st == "needs review" else ("pipeline.html" if st == "extracting" else "document.html")
        out.append(f'<tr><td><input type="checkbox" aria-label="Select {f}"></td><td><a href="{href}">{f}</a></td><td>{t}</td>'
                   f'<td>{tag(st, k)}</td><td>{chk}</td><td>{strat}</td><td>{when}</td></tr>')
    return "".join(out)


app("inbox.html", "Documents", "inbox", head("Documents", "Everything uploaded to this organisation, newest first.",
    '<a class="btn btn--ink sm" href="upload.html">Upload</a>') + f"""
<div class="filters" role="group" aria-label="Filter by status">
  <a class="chip" aria-current="true" href="inbox.html">All 1,284</a><a class="chip" href="inbox.html?status=done">Done 1,046</a><a class="chip" href="review.html">Needs review 23</a><a class="chip" href="pipeline.html">Processing 12</a><a class="chip" href="inbox.html?status=failed">Failed 3</a>
  <span style="flex:1"></span><a class="chip" href="inbox.html?type=invoice">Type: any</a><a class="chip" href="inbox.html?range=7d">Last 7 days</a>
</div>
<section class="panel"><table class="table">
  <thead><tr><th><span class="visually-hidden">Select</span></th><th>File</th><th>Type</th><th>Status</th><th>Checks</th><th>Read with</th><th>Received</th></tr></thead>
  <tbody>{doc_rows()}</tbody>
</table></section>
<details class="states"><summary>Other states of this table (empty, loading, error)</summary>
  <div class="grid3" style="margin-top:var(--space-sm)">
    <div class="panel state"><strong>No documents yet</strong><span>Upload an invoice to see it read and checked.</span><a class="btn btn--card sm" href="upload.html">Upload a file</a></div>
    <div class="panel body" aria-busy="true" style="display:grid;gap:var(--space-sm)"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton" style="width:60%"></div></div>
    <div class="panel state"><strong>Could not load documents</strong><span>The server did not answer. Your files are safe.</span><a class="btn btn--card sm" href="inbox.html">Try again</a></div>
  </div>
</details>""")

app("upload.html", "Upload", "upload", head("Upload", "PDF, PNG or JPEG, up to 50 MB each. You get a document id at once; reading happens in the background.") + f"""
<div class="grid-main">
  <section class="panel"><header><h2>What are you uploading?</h2><span class="grow"></span>
    <div class="groove" role="radiogroup" aria-label="Upload kind"><label><input type="radio" name="kind" checked>Single documents</label><label><input type="radio" name="kind">A case</label></div></header>
    <div class="body form">
      <div class="grid2">
        <div class="field"><label for="ct">Case type</label><select id="ct"><option>Insurance claim</option><option>Invoice batch</option></select><span class="hint">For a case only. Documents in a case are checked against each other.</span></div>
        <div class="field"><label for="cn">Case name</label><input id="cn" value="CLM-2026-0418, burst pipe"></div>
      </div>
      <div class="drop"><strong>Drop files here</strong><span>or</span><button class="btn btn--card sm" type="button">Choose files</button><span>Duplicates are spotted by content, so uploading twice is safe.</span></div>
    </div>
  </section>
  <section class="panel"><header><h2>This upload</h2></header>
    <table class="table"><tbody>
      <tr><td>claim_form_0418.pdf<span class="sub">doc_9Fa1, 2 pages</span></td><td>{tag("queued")}</td></tr>
      <tr><td>policy_HP-88213-B.pdf<span class="sub">doc_9Fa2, 12 pages</span></td><td>{tag("queued")}</td></tr>
      <tr><td>plumber_invoice.pdf<span class="sub">doc_9Fa3, 1 page</span></td><td>{tag("queued")}</td></tr>
      <tr><td>IMG_2207.jpeg<span class="sub">already uploaded: same file</span></td><td>{tag("duplicate", "soft")}</td></tr>
      <tr><td>notes.docx<span class="sub">only PDF, PNG, JPEG</span></td><td>{tag("not accepted", "fail")}</td></tr>
    </tbody></table>
  </section>
</div>
<section class="panel"><header><h2>The same from the API</h2></header><div class="body"><pre class="code">POST /v1/cases                     {{"kind": "insurance_claim", "title": "CLM-2026-0418"}}
POST /v1/cases/case_41/documents   file=@claim_form_0418.pdf   Idempotency-Key: clm-0418-form
202 {{"document_id": "doc_9Fa1", "status": "queued"}}</pre></div></section>""")

LANES = [("Queued", ["MLC-221.pdf", "scan_0102.jpg"]), ("Reading", ["policy_TR-1192.pdf 12 p", "scan_0101.jpg"]),
         ("Classifying", ["BW-7782.pdf"]), ("Extracting", ["BW-7781.pdf", "QEL-3303.pdf", "ALD-5530.pdf"]),
         ("Verifying", ["KOS-20440.pdf"]), ("Finished today", ["212 done", "31 to review"])]
lanes = "".join(f'<div class="lane"><header><h2>{n}</h2><span>{len(j) if n != "Finished today" else 243}</span></header>' +
                "".join(f'<div class="stock job"><b>{x}</b>{"page 2 of 3" if n == "Reading" else ""}</div>' for x in j) + "</div>"
                for n, j in LANES)
app("pipeline.html", "Pipeline", "pipeline", head("Pipeline", "Live view of the work queue. Each document moves left to right; a crash retries from the last saved step.") +
    f'<section class="lanes" aria-label="Pipeline stages">{lanes}</section>' + f"""
<div class="grid-main">
  <section class="panel"><header><h2>BW-7781.pdf, step by step</h2><span class="grow"></span>{tag("extracting")}</header>
    <ul class="steps">
      <li><span>Stored</span>{tag("done", "ok")}<span>original saved, sha256 9c1e..a7, idempotency key bw-7781</span><span class="t">0.3 s</span></li>
      <li><span>Page 1</span>{tag("OCR")}<span>no text layer; RapidOCR mean confidence 0.93, tilt 1.8 degrees fixed</span><span class="t">2.1 s</span></li>
      <li><span>Page 2</span>{tag("OCR")}<span>no text layer; mean confidence 0.88</span><span class="t">1.9 s</span></li>
      <li><span>Page 3</span>{tag("vision, off")}<span>mean confidence 0.41, 38% low lines: handwriting or stamp? Vision model is off, so page marked low quality</span><span class="t">1.7 s</span></li>
      <li><span>Classified</span>{tag("done", "ok")}<span>invoice, keyword score 0.94 (above 0.8, no model needed)</span><span class="t">0.1 s</span></li>
      <li><span>Extracting</span>{tag("running")}<span>label rules filled 11 of 14 fields; 3 left empty, model is off</span><span class="t">…</span></li>
      <li><span>Verifying</span>{tag("waiting", "soft")}<span>6 checks</span><span class="t"></span></li>
    </ul>
  </section>
  <section class="panel"><header><h2>Today</h2></header><div class="body"><dl class="kv">
    <dt>Pages read</dt><dd class="fig">1,883</dd><dt>Plain text</dt><dd class="fig">1,212</dd><dt>OCR</dt><dd class="fig">671</dd><dt>Vision model</dt><dd class="fig">0 (paid, switched off)</dd><dt>Retries</dt><dd class="fig">4</dd><dt>Median time</dt><dd class="fig">14 s per document</dd></dl></div></section>
</div>""")

FIELDS = [("vendor", "vendor_name", "Kestrel Office Supply", "0.99", '"Kestrel Office Supply"', [("quote found", "ok"), ("on vendor list", "ok")]),
          ("taxid", "vendor_tax_id", "EX-55-0192", "0.62", '"Tax ID EX-55-0192"', [("quote found", "ok"), ("OCR line 0.62", "")]),
          ("number", "invoice_number", "KOS-20431", "0.99", '"Invoice KOS-20431"', [("quote found", "ok"), ("not a duplicate", "ok")]),
          ("date", "issue_date", "2026-12-02", "0.98", '"Issued 02 Dec 2026"', [("quote found", "ok"), ("not in future", "ok")]),
          ("buyer", "buyer_name", "Harbor & Pine Distribution", "0.97", '"Bill to Harbor & Pine Distribution"', [("quote found", "ok")]),
          ("l2", "line_items[2].amount", "756.00", "0.96", '"Task chair, grey 4 x 189.00 756.00"', [("4 x 189.00 = 756.00", "ok")]),
          ("sub", "subtotal", "1565.00", "0.98", '"Subtotal 1,565.00"', [("lines add up", "ok")]),
          ("tax", "tax", "125.20", "0.98", '"Tax 8% 125.20"', [("8% of subtotal", "ok")]),
          ("total", "total", "1690.20", "0.99", '"Total due (USD) 1,690.20"', [("subtotal + tax = total", "ok")])]


def field_list(sid, fields):
    out = []
    for i, (key, name, val, conf, q, checks) in enumerate(fields):
        ch = "".join(tag(c, k) for c, k in checks)
        out.append(f'<li><button type="button" data-target="{sid}-{key}" aria-pressed="{"true" if i == 0 else "false"}">'
                   f'<span class="name">{name}</span><span class="conf">{conf}</span><span class="val">{val}</span><span></span>'
                   f'<span class="quote">page 1, quote “{q.strip(chr(34))}”</span><span class="checks">{ch}</span></button></li>')
    return "".join(out)


app("document.html", "Document viewer", "inbox", head("KOS-20431.pdf",
    "Invoice, 1 page, read with plain text. Click a field to see its box on the page.",
    f'{tag("done", "ok")}<a class="btn btn--card sm" href="document.html?format=json">Download JSON</a><a class="btn btn--card sm" href="review.html">Send to review</a>',
    '<a href="inbox.html">Documents</a> / KOS-20431.pdf') + f"""
<div class="viewer">
  <section class="pagebox" aria-label="Original page"><div class="tools"><span>Page 1 of 1</span><span class="grow"></span><span>Boxes show where each value was read</span></div>
    {invoice_sheet("doc").replace('class="vname" id="doc-vendor"', 'class="vname on" id="doc-vendor"')}
  </section>
  <div style="display:grid;gap:var(--space-lg)">
    <section class="panel"><header><h2>Extracted fields</h2><span class="grow"></span><span class="sub">schema invoice v3, rules only, cost $0.000</span></header>
      <ul class="fields">{field_list("doc", FIELDS)}</ul></section>
    <section class="panel"><header><h2>Checks</h2><span class="grow"></span><span class="sub">6 passed, 1 warning</span></header>
      <ul class="checklist">
        <li>{tag("pass", "ok")}<span>Schema valid<span class="sub">JSON matches invoice v3</span></span></li>
        <li>{tag("pass", "ok")}<span>Required fields present<span class="sub">vendor, number, issue date, total</span></span></li>
        <li>{tag("pass", "ok")}<span>Arithmetic<span class="sub">260.00 + 504.00 + 756.00 + 45.00 = 1,565.00; 1,565.00 + 125.20 = 1,690.20</span></span></li>
        <li>{tag("pass", "ok")}<span>Every quote is on its page<span class="sub">9 of 9 fields</span></span></li>
        <li>{tag("pass", "ok")}<span>Not a duplicate<span class="sub">no earlier KOS-20431 from this vendor</span></span></li>
        <li>{tag("pass", "ok")}<span>Vendor on approved list</span></li>
        <li>{tag("warn")}<span>Low OCR confidence on tax id<span class="sub">0.62, below 0.8; not blocking for this field</span></span></li>
      </ul></section>
  </div>
</div>""", script="viewer.js")

app("review.html", "Review queue", "review", head("Review queue", "Documents a check stopped. Fix the value, approve, or reject. Every change is saved for evaluations.") + f"""
<div class="filters"><a class="chip" aria-current="true" href="review.html">All 23</a><a class="chip" href="review.html?reason=arithmetic">Arithmetic 7</a><a class="chip" href="review.html?reason=confidence">Low confidence 9</a><a class="chip" href="review.html?reason=unknown">Unknown type 4</a><a class="chip" href="review.html?reason=case">Case mismatch 3</a></div>
<div class="viewer">
  <section class="panel"><table class="table">
    <thead><tr><th>Document</th><th>Why</th><th>Waiting</th></tr></thead>
    <tbody>
      <tr style="background:var(--color-paper-2)"><td><a href="review.html">ALD-5521.pdf</a><span class="sub">Alder Freight Co, invoice</span></td><td>{tag("arithmetic", "fail")}</td><td>4 min</td></tr>
      <tr><td><a href="review.html">scan_0091.jpg</a><span class="sub">Sorrel Cleaning Services</span></td><td>{tag("low confidence", "fail")}</td><td>9 min</td></tr>
      <tr><td><a href="review.html">letter_from_vendor.pdf</a><span class="sub">type unknown</span></td><td>{tag("unknown type", "fail")}</td><td>1 h</td></tr>
      <tr><td><a href="case.html">CLM-2026-0418</a><span class="sub">case, 9 documents</span></td><td>{tag("amounts differ", "fail")}</td><td>21 min</td></tr>
      <tr><td><a href="review.html">QEL-3290.pdf</a><span class="sub">Quillon Electrical</span></td><td>{tag("missing field", "fail")}</td><td>2 h</td></tr>
    </tbody></table></section>
  <section class="panel"><header><h2>ALD-5521.pdf</h2><span class="grow"></span><span class="sub">assigned to you</span></header>
    <div class="body" style="display:grid;gap:var(--space-md)">
      <div class="reason"><strong>Arithmetic failed.</strong> Subtotal 2,400.00 + tax 192.00 = 2,592.00, but the total read from page 1 is 2,952.00. Either the vendor made a mistake or two digits were swapped.</div>
      {invoice_sheet("rv", vendor="Alder Freight Co", number="ALD-5521", date="05 Dec 2026", due="04 Jan 2027",
                     lines=[("Linehaul, Example City to Port Town", "1", "2,100.00", "2,100.00"), ("Fuel surcharge", "1", "220.00", "220.00"), ("Liftgate", "1", "80.00", "80.00")],
                     subtotal="2,400.00", tax="192.00", total="2,952.00", fail_total=True, on=("total",))}
      <div class="form">
        <div class="field bad"><label for="tot">total</label><input id="tot" value="2952.00"><span class="hint">Read from page 1: “Total due (USD) 2,952.00”. Expected 2,592.00 from the other fields.</span></div>
        <div class="field"><label for="why">Note (optional)</label><input id="why" placeholder="e.g. vendor confirmed 2,592.00 by phone"></div>
      </div>
    </div>
    <div class="decide"><button class="btn btn--ink sm">Correct to 2,592.00 and approve</button><button class="btn btn--card sm">Approve as read</button><button class="btn btn--card sm">Reject, ask vendor</button></div>
  </section>
</div>""")

CASE_DOCS = [("claim_form_0418.pdf", "Claim form", "2", "done"), ("policy_HP-88213-B.pdf", "Policy", "12", "done"),
             ("plumber_invoice.pdf", "Invoice", "1", "done"), ("flooring_invoice.pdf", "Invoice", "2", "done"),
             ("medical_note.pdf", "Medical report", "1", "done"), ("IMG_2204.jpeg to IMG_2207.jpeg", "Photos (4)", "4", "done")]
app("case.html", "Case view", "case", head("CLM-2026-0418, burst pipe in kitchen",
    "Insurance claim. Claimant Daniel Ferreira (made up). 9 documents, 22 pages.",
    f'{tag("needs review", "fail")}<a class="btn btn--card sm" href="upload.html">Add documents</a>',
    '<a href="case.html">Cases</a> / CLM-2026-0418') + f"""
<div class="grid-main">
  <div style="display:grid;gap:var(--space-lg)">
    <section class="panel"><header><h2>Cross-document checks</h2><span class="grow"></span><span class="sub">3 passed, 1 failed, 1 needs a person</span></header>
      <ul class="checklist">
        <li>{tag("pass", "ok")}<span>Same policy number on every document<span class="sub">HP-88213-B on claim form p.1, policy p.1, both invoices</span></span></li>
        <li>{tag("pass", "ok")}<span>Incident date inside the policy period<span class="sub">14 Nov 2026 is within 01 Mar 2026 to 28 Feb 2027 (policy p.1)</span></span></li>
        <li>{tag("pass", "ok")}<span>Claimant name matches<span class="sub">claim form p.1 and policy p.1</span></span></li>
        <li>{tag("fail", "fail")}<span>Claimed amount equals the invoices<span class="sub">claim form says 6,450.00; invoices add up to 1,180.00 + 5,800.00 = 6,980.00</span></span></li>
        <li>{tag("person")}<span>Photos show water damage<span class="sub">vision model is off, so a person looks at the 4 photos</span></span></li>
      </ul></section>
    <section class="panel"><header><h2>Coverage question</h2><span class="grow"></span><a class="chip" href="ask.html">Ask another</a></header>
      <div class="answer">
        <p><strong>Is water damage from a burst pipe covered, and up to what amount?</strong></p>
        <p>Yes, sudden and accidental water escape from a fixed pipe is covered <a class="cite" href="#">policy p.4</a>. Damage from a slow leak over weeks is excluded <a class="cite" href="#">policy p.7</a>. The limit for this section is 10,000.00 with a 250.00 excess <a class="cite" href="#">policy p.2</a>. The claim form describes a pipe that “split overnight” <a class="cite" href="#">claim form p.1</a>, which reads as sudden.</p>
        <p class="sub">Answer drafted from 4 cited passages. A person makes the coverage decision.</p>
      </div></section>
  </div>
  <section class="panel"><header><h2>Documents</h2></header>
    <table class="table"><tbody>{"".join(f'<tr><td><a href="document.html">{f}</a><span class="sub">{t}, {p} p.</span></td><td>{tag(s, "ok")}</td></tr>' for f, t, p, s in CASE_DOCS)}</tbody></table></section>
</div>""")

app("ask.html", "Ask", "ask", head("Ask across documents", "Answers come only from your documents, and every sentence cites a page.") + f"""
<form class="filters" action="ask.html"><label class="visually-hidden" for="ask">Question</label>
  <input id="ask" class="search" style="width:min(640px,100%);min-height:44px" value="What payment terms do Alder Freight invoices use, and is there a late fee?">
  <button class="btn btn--ink sm" type="submit">Ask</button>
  <a class="chip" href="ask.html?scope=all">In: all invoices</a><a class="chip" href="ask.html?mode=bm25" aria-pressed="true">Search: keyword (free)</a><a class="chip" href="ask.html?mode=hybrid">Hybrid + rerank (paid, off)</a>
</form>
<div class="grid-main">
  <section class="panel"><header><h2>Answer</h2></header><div class="answer">
    <p>All three Alder Freight invoices this quarter ask for payment within 30 days <a class="cite" href="document.html">ALD-5521 p.1</a> <a class="cite" href="document.html">ALD-5498 p.1</a>. A late fee of 1.5% a month applies after the due date <a class="cite" href="document.html">ALD-5498 p.2</a>. The newest invoice does not mention a late fee <a class="cite" href="document.html">ALD-5530 p.1</a>.</p>
    <p class="sub">Keyword search found 6 passages; 4 were cited. No model wrote this mockup answer; in the app an LLM drafts it from the passages, and a citation check confirms each cited page holds the words.</p>
  </div></section>
  <section class="panel"><header><h2>Passages used</h2></header><ul class="sources">
    <li><b>ALD-5521 p.1</b>, score 12.4<q>Terms: net 30 from invoice date.</q></li>
    <li><b>ALD-5498 p.1</b>, score 11.9<q>Payment terms: 30 days.</q></li>
    <li><b>ALD-5498 p.2</b>, score 9.7<q>Overdue balances accrue 1.5% per month.</q></li>
    <li><b>ALD-5530 p.1</b>, score 8.2<q>Terms: net 30.</q></li>
  </ul></section>
</div>""")

SCHEMA_ROWS = [("vendor_name", "text", "yes", "Company that sent the invoice", "vendor, from"),
               ("vendor_tax_id", "text", "no", "Vendor tax or VAT number", "tax id, vat"),
               ("invoice_number", "text", "yes", "Invoice number as printed", "invoice, invoice no"),
               ("issue_date", "date", "yes", "Date the invoice was issued", "issued, date"),
               ("due_date", "date", "no", "Payment due date", "due"),
               ("line_items[]", "table", "no", "description, quantity, unit price, amount", "table"),
               ("subtotal", "money", "no", "Before tax", "subtotal"),
               ("tax", "money", "no", "Tax amount", "tax, vat"),
               ("total", "money", "yes", "Amount due", "total, amount due")]
app("schemas.html", "Schemas", "schemas", head("Schemas", "What to pull out of each document type. Changes make a new version; old results keep theirs.",
    '<a class="btn btn--card sm" href="schemas.html?new=1">New document type</a><button class="btn btn--ink sm">Save as v4</button>') + f"""
<div class="tabs"><a href="schemas.html" aria-current="page">Invoice v3</a><a href="schemas.html?t=claim">Claim form v1</a><a href="schemas.html?t=policy">Policy v1</a><a href="schemas.html?t=unknown">Unknown</a></div>
<div class="grid-main">
  <section class="panel"><header><h2>Fields</h2><span class="grow"></span><button class="btn btn--card sm">Add field</button></header>
    <table class="table"><thead><tr><th>Name</th><th>Type</th><th>Required</th><th>Description, told to the model</th><th>Label hints, for rules</th></tr></thead>
    <tbody>{"".join(f"<tr><td class='fig'>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td><td>{e}</td></tr>" for a, b, c, d, e in SCHEMA_ROWS)}</tbody></table></section>
  <section class="panel"><header><h2>As JSON Schema</h2></header><pre class="editor">{{
  "title": "Invoice",
  "version": 3,
  "type": "object",
  "required": ["vendor_name",
    "invoice_number", "issue_date",
    "total"],
  "properties": {{
    "total": {{
      "type": "number",
      "description": "Amount due"
    }},
    …
  }}
}}</pre></section>
</div>""")

RULES = [("arithmetic.lines", "arithmetic", "sum(line_items.amount) = subtotal, within 0.01", "yes", "on"),
         ("arithmetic.total", "arithmetic", "subtotal + tax = total, within 0.01", "yes", "on"),
         ("evidence.quote", "evidence", "every quote is on its page and holds its value", "yes", "on"),
         ("required", "schema", "required fields present", "yes", "on"),
         ("duplicate", "business", "vendor_name + invoice_number not seen before", "yes", "on"),
         ("dates.not_future", "business", "issue_date <= today", "no", "on"),
         ("dates.order", "business", "due_date >= issue_date", "no", "on"),
         ("vendor.approved", "business", "vendor_name in list 'approved vendors' (41)", "yes", "on"),
         ("confidence.min", "confidence", "field confidence >= 0.8 on required fields", "yes", "on"),
         ("total.limit", "business", "total <= 25,000.00 or a second approver", "yes", "off")]
app("rules.html", "Verification rules", "rules", head("Verification rules", "Checks run in plain code after extraction. A blocking rule that fails sends the document to review.",
    '<button class="btn btn--card sm">Test on last 200 documents</button><button class="btn btn--ink sm">Add rule</button>') + f"""
<div class="tabs"><a href="rules.html" aria-current="page">Invoice</a><a href="rules.html?t=claim">Insurance claim case</a></div>
<section class="panel"><table class="table"><thead><tr><th>Rule</th><th>Kind</th><th>What it checks</th><th>Blocking</th><th>On</th></tr></thead>
<tbody>{"".join(f"<tr><td class='fig'>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td><td><input type='checkbox' aria-label='{a} on' {'checked' if e == 'on' else ''}></td></tr>" for a, b, c, d, e in RULES)}</tbody></table></section>
<section class="panel"><header><h2>Test run: total.limit on the last 200 documents</h2><span class="grow"></span><span class="sub">dry run, nothing changes</span></header>
  <div class="body"><dl class="kv"><dt>Would fail</dt><dd class="fig">3 documents</dd><dt>Would send to review</dt><dd class="fig">3 more than today (review rate 11.5% to 13.0%)</dd><dt>Examples</dt><dd><a href="document.html">QEL-3301.pdf</a>, <a href="document.html">ALD-5490.pdf</a>, <a href="document.html">BW-7702.pdf</a></dd></dl></div></section>""")

PIPES = [("A. OCR only", "free", "88.1%", "61%", "100%", "92%", "9 s", "$0.000"),
         ("B. OCR + LLM", "paid", "94.6%", "79%", "99.3%", "96%", "17 s", "$0.006"),
         ("C. VLM + LLM", "paid", "95.2%", "82%", "98.7%", "94%", "31 s", "$0.041"),
         ("D. OCR + VLM on poor pages + checks", "paid", "96.8%", "86%", "100%", "98%", "15 s", "$0.009")]
FIELD_ACC = [("invoice_number", 99), ("issue_date", 98), ("vendor_name", 97), ("total", 97), ("tax", 94),
             ("line_items", 86), ("vendor_tax_id", 81), ("due_date", 79)]
app("evals.html", "Evaluations", "evals", head("Evaluations", "Pipelines scored on the same documents and the same answer key.",
    '<button class="btn btn--card sm">Run pipeline A (free)</button><button class="btn btn--ink sm" aria-disabled="true" title="Paid: needs your OK">Run B to D (paid)</button>') + f"""
<p class="reason" style="border-color:var(--color-ink-2)"><strong>SAMPLE numbers for the mockup.</strong> Nothing has been measured yet. Dataset: invoices-synthetic-150 (SYNTHETIC, 150 invoices, 6 layouts, clean, scanned and photographed, 22 with planted errors). Targets are in docs/PLAN.md section 9.</p>
<section class="panel"><header><h2>Pipeline comparison</h2><span class="grow"></span><span class="sub">invoices-synthetic-150</span></header>
<table class="table"><thead><tr><th>Pipeline</th><th>Cost type</th><th class="num">Field accuracy</th><th class="num">Exact match per doc</th><th class="num">JSON valid</th><th class="num">Planted errors caught</th><th class="num">p50 latency</th><th class="num">Cost per doc</th></tr></thead>
<tbody>{"".join(f"<tr><td{' class=best' if p.startswith('D') else ''}>{p}</td><td>{tag(c, 'soft' if c == 'paid' else '')}</td>" + "".join(f"<td class='num'>{x}</td>" for x in r) + "</tr>" for p, c, *r in PIPES)}</tbody></table></section>
<div class="grid2">
  <section class="panel"><header><h2>Field accuracy, pipeline D</h2></header><div class="body hbars">
    {"".join(f'<div><span class="fig">{n}</span><span class="bar"><i style="width:{v}%"></i></span><b>{v}%</b></div>' for n, v in FIELD_ACC)}
  </div></section>
  <section class="panel"><header><h2>Search: Recall@K and citations</h2><span class="grow"></span><span class="sub">60 SYNTHETIC questions</span></header>
    <table class="table"><thead><tr><th>Search</th><th class="num">Recall@1</th><th class="num">Recall@5</th><th class="num">Recall@10</th><th class="num">Citations right</th></tr></thead>
    <tbody><tr><td>Keyword (BM25), free</td><td class="num">0.58</td><td class="num">0.81</td><td class="num">0.88</td><td class="num">90%</td></tr>
    <tr><td>Hybrid (BM25 + embeddings)</td><td class="num">0.66</td><td class="num">0.90</td><td class="num">0.95</td><td class="num">93%</td></tr>
    <tr><td class="best">Hybrid + rerank</td><td class="num">0.79</td><td class="num">0.94</td><td class="num">0.96</td><td class="num">96%</td></tr></tbody></table>
    <div class="body"><p class="sub">Human corrections recorded: 214 fields from 61 documents, added to the eval set each night.</p></div></section>
</div>""")

VOL = [62, 71, 58, 80, 94, 40, 22, 88, 97, 91, 104, 99, 46, 31]
REV = [9, 12, 8, 11, 17, 6, 3, 13, 15, 12, 18, 14, 7, 4]
cols = "".join(f'<i style="height:{v}%" title="{v} documents"></i><i class="rev" style="height:{r}%" title="{r} to review"></i>' for v, r in zip(VOL, REV))
app("analytics.html", "Analytics", "analytics", head("Analytics", "Last 14 days.",
    '<a class="chip" href="analytics.html?range=14d" aria-current="true">14 days</a><a class="chip" href="analytics.html?range=90d">90 days</a>') + f"""
<div class="stats"><div><b>983</b><span>documents</span></div><div><b>81.4%</b><span>straight through, no person</span></div><div><b>16.9%</b><span>sent to review</span></div><div><b>14 s</b><span>median time to done</span></div></div>
<div class="grid-main">
  <section class="panel"><header><h2>Documents per day</h2><span class="grow"></span><span class="legend"><span>processed</span><span class="rev">sent to review</span></span></header>
    <div class="body"><div class="cols" role="img" aria-label="Documents per day over 14 days, sample">{cols}</div><div class="axis"><span>11 Dec</span><span>17 Dec</span><span>24 Dec</span></div></div></section>
  <section class="panel"><header><h2>Why documents went to review</h2></header><div class="body hbars">
    <div><span>Low confidence</span><span class="bar"><i style="width:42%"></i></span><b>42%</b></div>
    <div><span>Arithmetic</span><span class="bar"><i style="width:23%"></i></span><b>23%</b></div>
    <div><span>Unknown type</span><span class="bar"><i style="width:15%"></i></span><b>15%</b></div>
    <div><span>Missing field</span><span class="bar"><i style="width:12%"></i></span><b>12%</b></div>
    <div><span>Case mismatch</span><span class="bar"><i style="width:8%"></i></span><b>8%</b></div>
  </div></section>
</div>
<section class="panel"><table class="table"><thead><tr><th>Document type</th><th class="num">Documents</th><th class="num">Straight through</th><th class="num">p50 latency</th><th class="num">p95 latency</th><th class="num">Cost per doc</th></tr></thead>
<tbody><tr><td>Invoice</td><td class="num">812</td><td class="num">84.0%</td><td class="num">12 s</td><td class="num">41 s</td><td class="num">$0.000</td></tr>
<tr><td>Claim form</td><td class="num">41</td><td class="num">63.4%</td><td class="num">18 s</td><td class="num">52 s</td><td class="num">$0.000</td></tr>
<tr><td>Policy</td><td class="num">39</td><td class="num">92.3%</td><td class="num">26 s</td><td class="num">70 s</td><td class="num">$0.000</td></tr>
<tr><td>Unknown</td><td class="num">91</td><td class="num">0%</td><td class="num">6 s</td><td class="num">15 s</td><td class="num">$0.000</td></tr></tbody></table></section>""")

app("integrations.html", "API keys and webhooks", "integrations", head("API keys and webhooks", "Keys belong to the organisation. A key is shown once, then only its last four characters.",
    '<button class="btn btn--ink sm">New API key</button>') + f"""
<section class="panel"><header><h2>API keys</h2></header><table class="table"><thead><tr><th>Name</th><th>Key</th><th>Created by</th><th>Last used</th><th><span class="visually-hidden">Actions</span></th></tr></thead>
<tbody><tr><td>ERP sync</td><td class="fig">fol_live_…8k2Q</td><td>Asha Verma</td><td>3 min ago</td><td><button class="btn btn--card sm">Revoke</button></td></tr>
<tr><td>Claims portal</td><td class="fig">fol_live_…Tz71</td><td>Jonas Weller</td><td>yesterday</td><td><button class="btn btn--card sm">Revoke</button></td></tr>
<tr><td>Old test key</td><td class="fig">fol_test_…a0P3</td><td>Asha Verma</td><td>{tag("revoked", "soft")}</td><td></td></tr></tbody></table></section>
<div class="grid2">
  <section class="panel"><header><h2>Webhooks</h2><span class="grow"></span><button class="btn btn--card sm">Add endpoint</button></header>
    <table class="table"><tbody><tr><td>https://erp.example.com/folio<span class="sub">document.done, document.needs_review</span></td><td>{tag("200 ok", "ok")}</td></tr>
    <tr><td>https://claims.example.com/hooks<span class="sub">case.updated</span></td><td>{tag("3 failed, retrying", "fail")}</td></tr></tbody></table></section>
  <section class="panel"><header><h2>Checking a webhook</h2></header><div class="body"><pre class="code">X-Folio-Signature: t=1766570000,v1=5d1f...
body: {{"event": "document.done", "document_id": "doc_7Hq2"}}

expected = hmac_sha256(secret, t + "." + body)
accept only if equal and t is under 5 minutes old</pre></div></section>
</div>""")

app("settings.html", "Settings", "settings", head("Settings", "Team, billing and usage, and which readers may spend money.") + f"""
<div class="tabs"><a href="#team" aria-current="page">Team</a><a href="#usage">Billing and usage</a><a href="#providers">Providers</a></div>
<section class="panel" id="team"><header><h2>Team</h2><span class="grow"></span><button class="btn btn--ink sm">Invite</button></header>
<table class="table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Can</th></tr></thead><tbody>
<tr><td>Asha Verma</td><td>asha@harborpine.example</td><td>Owner</td><td>everything, billing</td></tr>
<tr><td>Jonas Weller</td><td>jonas@harborpine.example</td><td>Admin</td><td>schemas, rules, keys</td></tr>
<tr><td>Priya Nandakumar</td><td>priya@harborpine.example</td><td>Reviewer</td><td>approve and correct</td></tr>
<tr><td>Tom Okoro</td><td>tom@harborpine.example</td><td>Viewer</td><td>read only</td></tr>
<tr><td>maria@harborpine.example</td><td></td><td>{tag("invited", "soft")}</td><td>Reviewer</td></tr></tbody></table></section>
<div class="grid2">
  <section class="panel" id="usage"><header><h2>Billing and usage, December</h2><span class="grow"></span><span class="sub">Team plan, sample prices</span></header><div class="body" style="display:grid;gap:var(--space-md)">
    <div class="hbars"><div><span>Pages, 7,412 of 10,000</span><span class="bar"><i style="width:74%"></i></span><b>74%</b></div>
    <div><span>Paid model spend, $18.40 of $25.00 cap</span><span class="bar"><i style="width:74%"></i></span><b>74%</b></div></div>
    <p class="sub">At the cap, paid readers switch off and documents fall back to the free path. They are never silently skipped.</p></div></section>
  <section class="panel" id="providers"><header><h2>Providers</h2><span class="grow"></span><span class="sub">all paid ones off by default</span></header>
    <table class="table"><tbody>
      <tr><td>Plain text, RapidOCR, label rules, keyword search</td><td>{tag("free, always on", "ok")}</td></tr>
      <tr><td>LLM for missing fields</td><td><input type="checkbox" aria-label="LLM on"> off</td></tr>
      <tr><td>Vision model for poor pages</td><td><input type="checkbox" aria-label="VLM on"> off</td></tr>
      <tr><td>Embeddings and rerank</td><td><input type="checkbox" aria-label="Embeddings on"> off</td></tr>
      <tr><td>Azure Document Intelligence</td><td>{tag("needs a key", "soft")}</td></tr>
      <tr><td>LLMWhisperer</td><td>{tag("needs a key", "soft")}</td></tr></tbody></table></section>
</div>""")

# ================================================================= INDEX

PAGES = [
    ("Public", [("landing.html", "Landing page"), ("product.html", "Product: the 8 parts"), ("use-cases.html", "Use cases: invoices and claims"),
                ("pricing.html", "Pricing (sample)"), ("docs.html", "Docs and API overview"), ("signup.html", "Sign up"),
                ("login.html", "Log in"), ("forgot.html", "Forgot password")]),
    ("App", [("onboarding.html", "Onboarding: organisation and template"), ("inbox.html", "Documents list with status"),
             ("upload.html", "Upload: single files or a case"), ("pipeline.html", "Pipeline view and per-page strategy"),
             ("document.html", "Document viewer: page, boxes, fields, checks"), ("review.html", "Review queue"),
             ("case.html", "Case view: claim, cross-document checks, coverage answer"), ("ask.html", "Ask across documents"),
             ("schemas.html", "Schemas editor"), ("rules.html", "Verification rules editor"), ("evals.html", "Evaluations dashboard"),
             ("analytics.html", "Analytics"), ("integrations.html", "API keys and webhooks"), ("settings.html", "Settings: team, billing, providers")]),
]
groups = "".join(f'<h2 style="margin:var(--space-xl) 0 var(--space-sm)">{g}</h2><ul class="ruled">' +
                 "".join(f'<li><strong><a href="{h}">{t}</a></strong><span class="fig">{h}</span><a href="shots/{h[:-5]}.png">screenshot</a></li>' for h, t in items) + "</ul>"
                 for g, items in PAGES)
(OUT / "index.html").write_text(doc("All pages", "site.css", f"""<main class="container" style="padding-block:var(--space-2xl)">
<h1 style="font-size:var(--text-display-s)">Folio mockups</h1>
<p class="lead" style="margin-top:var(--space-md);color:var(--color-ink-2)">Milestone 0: clickable, static pages. No backend. Built by build.py.</p>
<p class="note" style="margin-top:var(--space-md)">{SAMPLE}</p>
{groups}
</main>"""))

print("wrote", len(list(OUT.glob("*.html"))), "pages")

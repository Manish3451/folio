import { Link } from "react-router";
import { InvoiceSheet } from "../../components/InvoiceSheet";
import { Tag } from "../../components/ui";
import { useTitle } from "../../lib/useTitle";

export default function Landing() {
  useTitle("Document intelligence with proof");
  const origin = window.location.origin;
  return (
    <>
      <section className="desk hero">
        <div className="container hero-grid">
          <div>
            <h1>Every value, with its proof.</h1>
            <p className="lead">Folio reads invoices and claims, checks each field, and shows its source.</p>
            <div className="actions">
              <Link className="btn btn--ink" to="/signup">
                Start free
              </Link>
              <Link className="btn btn--card" to="/product">
                See how it works
              </Link>
            </div>
            <p className="note">The invoice on the right is a made-up sample.</p>
          </div>
          <div className="scene" aria-label="A sample invoice with a box around each extracted value">
            <InvoiceSheet on={["vendor", "total", "l2"]} />
            <div className="stock card">
              <span className="pressed">Verified</span>
              <p>
                <strong>total</strong>
              </p>
              <dl>
                <dt>value</dt>
                <dd className="fig">1690.20</dd>
                <dt>page</dt>
                <dd>1, box 0.71 to 0.92</dd>
                <dt>quote</dt>
                <dd>“Total due (USD) 1,690.20”</dd>
              </dl>
              <p>Subtotal plus tax equals total. The quote is on the page.</p>
            </div>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container split">
          <div>
            <h2>When the numbers disagree, a person decides.</h2>
            <p className="lead">Folio never guesses. A failed check sends the document to review, with the reason.</p>
          </div>
          <div className="stock flag">
            <h3>Needs review: arithmetic</h3>
            <p>Invoice ALD-5521 from Alder Freight Co. (a made-up example)</p>
            <ol>
              <li>
                <span className="fig">2,400.00 + 192.00 = 2,592.00</span>
              </li>
              <li>
                The page says <span className="fig">2,952.00</span>
              </li>
              <li>Sent to the review queue, not to your ledger.</li>
            </ol>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <h2>Two desks first.</h2>
          <p className="lead">Start with a template, then edit the fields and rules to fit your work.</p>
          <div className="desks">
            <article className="stock">
              <h3>Invoices</h3>
              <p>Vendor, dates, line items, tax and totals, checked against each other and your vendor list.</p>
              <Link to="/use-cases#invoices">How invoices work</Link>
            </article>
            <article className="stock">
              <h3>Insurance claims</h3>
              <p>A claim form, the policy, invoices and photos read as one case, with the coverage question answered from the policy.</p>
              <Link to="/use-cases#claims">How claims work</Link>
            </article>
          </div>
        </div>
      </section>

      <section className="section board">
        <div className="container split">
          <div>
            <h2>Free by default.</h2>
            <p className="lead">The local path reads text PDFs and scans with no account and no key. Paid readers are switches you turn on.</p>
          </div>
          <ul className="ruled">
            <li>
              <strong>Plain text</strong>
              <span>PDFs with a text layer</span>
              <Tag>free</Tag>
            </li>
            <li>
              <strong>OCR with layout</strong>
              <span>Scans and photos, run locally</span>
              <Tag>free</Tag>
            </li>
            <li>
              <strong>Vision model</strong>
              <span>Only the pages OCR reads badly</span>
              <Tag>off until you switch it on</Tag>
            </li>
            <li>
              <strong>Embeddings and rerank</strong>
              <span>Better search across documents</span>
              <Tag>off until you switch it on</Tag>
            </li>
          </ul>
        </div>
      </section>

      <section className="section">
        <div className="container split">
          <div>
            <h2>One call to start.</h2>
            <p className="lead">Upload returns at once. Poll the document or take a webhook when it is done.</p>
            <div className="actions" style={{ marginTop: "var(--space-lg)" }}>
              <Link className="btn btn--card" to="/docs">
                Read the API
              </Link>
            </div>
          </div>
          <div className="stock code">
            <pre>{`curl -X POST ${origin}/v1/documents \\
  -H "Authorization: Bearer $FOLIO_KEY" \\
  -H "Idempotency-Key: kos-20431" \\
  -F file=@invoice.pdf

202 Accepted
{"document_id": "…", "status": "queued"}`}</pre>
          </div>
        </div>
      </section>
    </>
  );
}

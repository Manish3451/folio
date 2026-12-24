import { useTitle } from "../../lib/useTitle";

const CALLS: [string, string][] = [
  ["POST /v1/documents", "Upload one file (multipart: file, optional case_id, pipeline). Returns 202 with document_id and status queued. Send Idempotency-Key to make retries safe."],
  ["GET /v1/documents", "List documents: ?status=, type=, q=, case_id=, days=, cursor=, limit=. Status processing means any in-flight step."],
  ["GET /v1/documents/{id}", "Status, type, pages with their reader, and the extraction: every field with page, box, quote, confidence and checks."],
  ["GET /v1/documents/{id}/pages/{n}", "One page: a short-lived image link and every line with its box and confidence."],
  ["GET /v1/documents/{id}/events", "The pipeline timeline, with the strategy chosen for each page."],
  ["GET /v1/documents/{id}/json", "The extracted data with its evidence, as a JSON file."],
  ["POST /v1/documents/{id}/reprocess", "Run the pipeline again, optionally with another pipeline."],
  ["POST /v1/cases", "Make a case (insurance_claim or invoice_batch), then POST files to /v1/cases/{id}/documents."],
  ["GET /v1/cases/{id}", "The case documents, cross-document checks and key facts."],
  ["GET /v1/review", "The review queue (?reason=, status=open). POST /v1/review/{id} with approve, correct or reject."],
  ["POST /v1/ask", "A question over documents or a case. Returns sentences with citations and the passages used."],
  ["/v1/schemas, /v1/rules", "Read and edit document types and checks. POST /v1/rules/test is a dry run on recent documents."],
  ["/v1/evals", "Evaluation runs and their metrics. POST /v1/evals/run starts the free pipeline."],
  ["/v1/api-keys, /v1/webhooks", "Organisation API keys and signed webhooks (document.done, document.needs_review, document.failed, case.updated)."],
];

export default function Docs() {
  useTitle("Docs and API");
  return (
    <>
      <section className="page-head container">
        <h1>The API in one page.</h1>
        <p className="lead">
          JSON over HTTPS, signed in or with an organisation API key: <code>Authorization: Bearer fol_live_…</code>. Errors come
          back as <code>{`{"detail": "…"}`}</code>. Every field of every call is in the{" "}
          <a href="/v1/docs">interactive OpenAPI reference</a>.
        </p>
      </section>
      <section className="container split" style={{ paddingBottom: "var(--space-3xl)" }}>
        <table className="api">
          <thead>
            <tr>
              <th>call</th>
              <th>what it does</th>
            </tr>
          </thead>
          <tbody>
            {CALLS.map(([call, what]) => (
              <tr key={call}>
                <td>{call}</td>
                <td>{what}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div style={{ display: "grid", gap: "var(--gap-columns)", alignContent: "start" }}>
          <div className="stock code">
            <pre>{`GET /v1/documents/{id}      (shape of the answer)

{
  "status": "needs_review",
  "doc_type": "invoice",
  "extraction": {
    "data": { "total": 2952.00, ... },
    "fields": [{
      "path": "total",
      "value": 2952.00,
      "confidence": 0.97,
      "page": 1,
      "box": {"left": 0.71, "top": 0.86,
              "right": 0.92, "bottom": 0.89},
      "quote": "Total due (USD) 2,952.00",
      "checks": ["arithmetic.total"]
    }],
    "checks": [{
      "name": "arithmetic.total",
      "status": "fail",
      "message": "2,400.00 + 192.00 = 2,592.00, but total is 2,952.00",
      "expected": 2592.00
    }]
  }
}`}</pre>
          </div>
          <div className="stock code">
            <pre>{`Webhook signature

X-Folio-Signature: t=<unix seconds>,v1=<hex>
v1 = hmac_sha256(secret, t + "." + raw_body)
accept only if equal and t is under 5 minutes old`}</pre>
          </div>
        </div>
      </section>
    </>
  );
}

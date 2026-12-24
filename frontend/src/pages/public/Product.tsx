import { Tag } from "../../components/ui";
import { useTitle } from "../../lib/useTitle";

const MODULES: [string, string, string][] = [
  ["Ingestion", "Stores the original, stops duplicates, queues the job. Upload returns in under a second.", "async"],
  ["OCR and layout", "Picks plain text, OCR or a vision model for each page, and records why.", "per page"],
  ["Classification", "Names the document type, or says unknown instead of guessing.", "unknown is allowed"],
  ["Extraction", "Fills your schema as JSON. Every value keeps its page, box and quote.", "schema JSON"],
  ["Search and evidence", "Answers questions across documents, citing the pages it used.", "hybrid search"],
  ["Verification", "Schema, required fields, arithmetic, quote on the page, cross-document and business rules.", "code, not AI"],
  ["Human review", "Doubtful items wait for a person: approve, correct or reject.", "queue"],
  ["Evaluation", "Every correction becomes test data; pipelines are scored side by side.", "measured"],
];

export default function Product() {
  useTitle("Product");
  return (
    <>
      <section className="page-head container">
        <h1>Eight parts, one loop.</h1>
        <p className="lead">Each document goes through the same steps. Models read; plain code checks.</p>
      </section>
      <section className="container" style={{ paddingBottom: "var(--space-2xl)" }}>
        <ul className="ruled modules">
          {MODULES.map(([name, what, tag]) => (
            <li key={name}>
              <strong>{name}</strong>
              <span>{what}</span>
              <Tag>{tag}</Tag>
            </li>
          ))}
        </ul>
      </section>
      <section className="section desk">
        <div className="container split">
          <div>
            <h2>Why page 3 went to the vision model.</h2>
            <p className="lead">The router writes down its reason for each page, so you can see what was spent and why.</p>
          </div>
          <div className="stock code">
            <pre className="diagram">{`page 1  text layer found         ─▶ plain text   free
page 2  no text layer            ─▶ OCR          free
        mean confidence 0.91     ─▶ keep OCR
page 3  no text layer            ─▶ OCR          free
        mean confidence 0.44     ─▶ vision model (if on)
        "handwriting or stamp?"     else: review`}</pre>
          </div>
        </div>
      </section>
    </>
  );
}

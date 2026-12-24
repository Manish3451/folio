/**
 * An answer from POST /v1/ask: each sentence with its citation chips (link to the cited page), then a line
 * on how it was made. Unverified citations are marked: the quoted words were not found on that page.
 */
import { Link } from "react-router";
import type { Answer, Hit } from "../api/types";
import { formatMoney, plural } from "../lib/format";

function shortName(filename: string): string {
  return filename.replace(/\.[^.]+$/, "");
}

export function AnswerView({ answer }: { answer: Answer }) {
  if (!answer.answered || answer.sentences.length === 0)
    return (
      <div className="answer">
        <p>
          <strong>No answer found in these documents.</strong>
        </p>
        <p className="sub">Nothing relevant came up, so Folio says so instead of guessing. Try other words or a wider scope.</p>
      </div>
    );
  const cited = new Set(answer.sentences.flatMap((s) => s.citations.map((c) => `${c.document_id}:${c.page}`)));
  return (
    <div className="answer">
      <p>
        {answer.sentences.map((s, i) => (
          <span key={i}>
            {s.text}
            {s.citations.map((c, j) => (
              <Link
                key={j}
                className="cite"
                to={`/app/documents/${c.document_id}?page=${c.page}`}
                title={`${c.verified ? "" : "Not verified: "}“${c.quote}”`}
              >
                {shortName(c.filename)} p.{c.page}
                {c.verified ? "" : " ?"}
              </Link>
            ))}{" "}
          </span>
        ))}
      </p>
      <p className="sub">
        {answer.method === "extractive"
          ? `Quoted from the best passages, no model wrote it (free). ${plural(answer.passages.length, "passage")} found, ${plural(cited.size, "page")} cited.`
          : `Drafted by a model from ${plural(answer.passages.length, "passage")}, ${plural(cited.size, "page")} cited, cost ${formatMoney(answer.cost_usd, { precise: true })}.`}{" "}
        Search: {answer.mode.replace("_", " + ")}. A citation marked ? did not pass the quote check.
      </p>
    </div>
  );
}

export function Passages({ hits }: { hits: Hit[] }) {
  if (!hits.length) return <div className="state">No passages.</div>;
  return (
    <ul className="sources">
      {hits.map((h) => (
        <li key={h.chunk_id}>
          <Link to={`/app/documents/${h.document_id}?page=${h.page_from}`}>
            <b>
              {shortName(h.filename)} p.{h.page_from}
              {h.page_to !== h.page_from ? `–${h.page_to}` : ""}
            </b>
          </Link>
          , score {h.score.toFixed(3)}
          {h.keyword_rank !== null ? `, keyword #${h.keyword_rank}` : ""}
          {h.vector_rank !== null ? `, vector #${h.vector_rank}` : ""}
          <q>{h.text.length > 320 ? `${h.text.slice(0, 320)}…` : h.text}</q>
        </li>
      ))}
    </ul>
  );
}

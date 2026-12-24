/**
 * Ask across documents: POST /v1/ask with a scope (everything, one document type, or one case) and a search
 * mode from GET /v1/ask/modes. Modes the server cannot run (paid providers off) are shown but disabled.
 */
import { useState, type FormEvent } from "react";
import { errorMessage } from "../../api/client";
import { useAsk, useAskModes } from "../../api/hooks/ask";
import { useCases } from "../../api/hooks/cases";
import { useSchemas } from "../../api/hooks/schemas";
import type { SearchMode } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { AnswerView, Passages } from "../../components/AnswerView";
import { Button, EmptyState, PageHead, Panel, Spinner } from "../../components/ui";
import { humanize } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

const MODES: { key: SearchMode; label: string }[] = [
  { key: "keyword", label: "Search: keyword (free)" },
  { key: "hybrid", label: "Hybrid: keyword + embeddings" },
  { key: "hybrid_rerank", label: "Hybrid + rerank" },
];

export default function Ask() {
  useTitle("Ask");
  const { can } = useCurrent();
  const modes = useAskModes();
  const schemas = useSchemas();
  const cases = useCases();
  const ask = useAsk();
  const [question, setQuestion] = useState("");
  const [scope, setScope] = useState("all");
  const [picked, setPicked] = useState<SearchMode | null>(null);
  const mode = picked ?? modes.data?.default ?? "keyword";
  const types = Array.from(new Set((schemas.data ?? []).map((s) => s.doc_type)));

  function submit(e: FormEvent) {
    e.preventDefault();
    if (question.trim().length < 3) return;
    const [kind, value] = scope.split(":");
    ask.mutate({
      question: question.trim(),
      mode,
      doc_type: kind === "type" ? value : null,
      case_id: kind === "case" ? value : null,
    });
  }

  return (
    <>
      <PageHead title="Ask across documents" sub="Answers come only from your documents, and every sentence cites a page." />
      <form className="filters" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="ask">
          Question
        </label>
        <input
          id="ask"
          className="search"
          style={{ width: "min(640px, 100%)", minHeight: 44 }}
          value={question}
          minLength={3}
          maxLength={1000}
          placeholder="e.g. What payment terms do Alder Freight invoices use, and is there a late fee?"
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button variant="ink" type="submit" busy={ask.isPending} disabled={!can("reviewer") || question.trim().length < 3}>
          Ask
        </Button>
        <label className="visually-hidden" htmlFor="scope">
          Search in
        </label>
        <select id="scope" className="chip" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="all">In: all documents</option>
          {types.map((t) => (
            <option key={t} value={`type:${t}`}>
              In: all {humanize(t)} documents
            </option>
          ))}
          {(cases.data ?? []).map((c) => (
            <option key={c.id} value={`case:${c.id}`}>
              In case: {c.title}
            </option>
          ))}
        </select>
        <span role="group" aria-label="Search mode" style={{ display: "contents" }}>
          {MODES.map((m) => {
            const available = modes.data?.available.includes(m.key) ?? m.key === "keyword";
            return (
              <button
                key={m.key}
                type="button"
                className="chip"
                aria-pressed={mode === m.key}
                disabled={!available}
                title={available ? undefined : "Needs a paid provider switched on in Settings"}
                onClick={() => setPicked(m.key)}
              >
                {m.label}
                {available ? "" : " (paid, off)"}
              </button>
            );
          })}
        </span>
      </form>
      {!can("reviewer") ? <p className="note">Your role is viewer: asking needs the reviewer role.</p> : null}
      <div className="grid-main">
        <Panel title="Answer">
          {ask.isPending ? (
            <div className="state">
              <Spinner />
              <span>Searching your documents…</span>
            </div>
          ) : ask.isError ? (
            <div className="state" role="alert">
              <strong>Could not answer</strong>
              <span>{errorMessage(ask.error)}</span>
            </div>
          ) : ask.data ? (
            <AnswerView answer={ask.data} />
          ) : (
            <EmptyState title="Ask a question">Folio finds the passages first, then answers only from them, citing each page.</EmptyState>
          )}
        </Panel>
        <Panel title="Passages used">{ask.data ? <Passages hits={ask.data.passages} /> : <div className="state">Passages appear after a question.</div>}</Panel>
      </div>
    </>
  );
}

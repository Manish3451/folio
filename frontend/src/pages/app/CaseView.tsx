/**
 * One case: cross-document checks (re-run with POST /v1/cases/{id}/checks), key facts, its documents,
 * "Add documents" (upload into the case), and a coverage question answered by POST /v1/ask with case_id.
 */
import { useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { errorMessage } from "../../api/client";
import { useAsk } from "../../api/hooks/ask";
import { useCase, useRecheckCase } from "../../api/hooks/cases";
import { useUpload } from "../../api/hooks/documents";
import { useCurrent } from "../../auth/current";
import { AnswerView, Passages } from "../../components/AnswerView";
import { CheckList } from "../../components/CheckList";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, LoadingRows, PageHead, Panel, StatusChip, Tag } from "../../components/ui";
import { formatValue, humanize } from "../../lib/format";
import { rejectReason, uploadKey } from "../../lib/idempotency";
import { useTitle } from "../../lib/useTitle";
import { caseTone } from "./Cases";

interface FactSource {
  document_id: string;
  filename: string;
  page?: number | null;
}

/** CaseDetail.facts values arrive as {value, sources: [...]}; anything else is shown as a plain value. */
function asFact(v: unknown): { value: unknown; sources: FactSource[] } {
  if (v && typeof v === "object" && "value" in v) {
    const o = v as { value: unknown; sources?: FactSource[] };
    return { value: o.value, sources: Array.isArray(o.sources) ? o.sources : [] };
  }
  return { value: v, sources: [] };
}

export default function CaseView() {
  const { id } = useParams();
  const { can } = useCurrent();
  const notify = useToast();
  const kase = useCase(id);
  const recheck = useRecheckCase(id ?? "");
  const upload = useUpload();
  const ask = useAsk();
  const picker = useRef<HTMLInputElement>(null);
  const [question, setQuestion] = useState("");
  const [uploading, setUploading] = useState(false);
  useTitle(kase.data?.title ?? "Case");

  async function addFiles(files: File[]) {
    if (!id) return;
    setUploading(true);
    let queued = 0;
    for (const file of files) {
      const bad = rejectReason(file);
      if (bad) {
        notify(`${file.name}: ${bad}`, "bad");
        continue;
      }
      try {
        await upload.mutateAsync({ file, idempotencyKey: uploadKey(file), caseId: id });
        queued++;
      } catch (err) {
        notify(`${file.name}: ${errorMessage(err)}`, "bad");
      }
    }
    setUploading(false);
    if (queued) notify(`${queued} file${queued > 1 ? "s" : ""} added to the case.`, "good");
    void kase.refetch();
  }

  function submitQuestion(e: FormEvent) {
    e.preventDefault();
    if (question.trim().length < 3 || !id) return;
    ask.mutate({ question: question.trim(), case_id: id });
  }

  if (kase.isPending)
    return (
      <section className="panel">
        <LoadingRows rows={6} />
      </section>
    );
  if (kase.isError)
    return (
      <section className="panel">
        <ErrorState title="Could not load this case" error={kase.error} onRetry={() => void kase.refetch()} />
      </section>
    );
  const c = kase.data;
  const failed = c.checks.filter((x) => x.status === "fail").length;
  const warned = c.checks.filter((x) => x.status === "warn").length;
  const passed = c.checks.filter((x) => x.status === "pass").length;
  const facts = Object.entries(c.facts);

  return (
    <>
      <PageHead
        crumbs={
          <>
            <Link to="/app/cases">Cases</Link> / {c.title}
          </>
        }
        title={c.title}
        sub={`${humanize(c.kind, true)}. ${c.documents} document${c.documents === 1 ? "" : "s"}, ${c.pages} page${c.pages === 1 ? "" : "s"}.`}
        right={
          <>
            <Tag tone={caseTone(c.status)}>{humanize(c.status)}</Tag>
            {can("reviewer") ? (
              <>
                <Button busy={uploading} onClick={() => picker.current?.click()}>
                  Add documents
                </Button>
                <input
                  ref={picker}
                  type="file"
                  multiple
                  accept="application/pdf,image/png,image/jpeg"
                  className="visually-hidden"
                  tabIndex={-1}
                  aria-hidden="true"
                  onChange={(e) => {
                    void addFiles(Array.from(e.target.files ?? []));
                    e.target.value = "";
                  }}
                />
              </>
            ) : null}
          </>
        }
      />
      <div className="grid-main">
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <Panel
            title="Cross-document checks"
            right={
              <>
                <span className="sub">
                  {passed} passed{failed ? `, ${failed} failed` : ""}
                  {warned ? `, ${warned} need a person` : ""}
                </span>
                {can("reviewer") ? (
                  <Button
                    busy={recheck.isPending}
                    onClick={() => recheck.mutate(undefined, { onError: (err) => notify(errorMessage(err), "bad") })}
                  >
                    Run again
                  </Button>
                ) : null}
              </>
            }
          >
            {c.checks.length ? (
              <CheckList checks={c.checks} />
            ) : (
              <EmptyState title="No checks yet">They run when the documents in the case are read.</EmptyState>
            )}
          </Panel>
          <Panel title="Coverage question" right={<Link className="chip" to="/app/ask">Ask across everything</Link>}>
            <form className="body filters" onSubmit={submitQuestion}>
              <label className="visually-hidden" htmlFor="case-q">
                Question about this case
              </label>
              <input
                id="case-q"
                className="search"
                style={{ width: "min(560px, 100%)", minHeight: 44 }}
                value={question}
                minLength={3}
                maxLength={1000}
                placeholder="e.g. Is water damage from a burst pipe covered, and up to what amount?"
                onChange={(e) => setQuestion(e.target.value)}
              />
              <Button variant="ink" type="submit" busy={ask.isPending} disabled={!can("reviewer") || question.trim().length < 3}>
                Ask
              </Button>
            </form>
            {ask.isError ? (
              <div className="body">
                <p className="error-text" role="alert">
                  {errorMessage(ask.error)}
                </p>
              </div>
            ) : null}
            {ask.data ? (
              <>
                <div className="answer" style={{ paddingBottom: 0 }}>
                  <p>
                    <strong>{ask.data.question}</strong>
                  </p>
                </div>
                <AnswerView answer={ask.data} />
                <details className="states body">
                  <summary>Passages used ({ask.data.passages.length})</summary>
                  <Passages hits={ask.data.passages} />
                </details>
                <p className="body sub">A person makes the coverage decision.</p>
              </>
            ) : null}
          </Panel>
        </div>
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <Panel title="Documents">
            {c.items.length ? (
              <table className="table">
                <tbody>
                  {c.items.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <Link to={`/app/documents/${d.id}`}>{d.filename}</Link>
                        <span className="sub">
                          {d.doc_type ? humanize(d.doc_type, true) : "type pending"}
                          {d.page_count ? `, ${d.page_count} p.` : ""}
                        </span>
                      </td>
                      <td>
                        <StatusChip status={d.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <EmptyState title="No documents in this case">Add the claim form, the policy and the invoices.</EmptyState>
            )}
          </Panel>
          {facts.length ? (
            <Panel title="Key facts">
              <div className="body">
                <dl className="kv">
                  {facts.map(([k, v]) => {
                    const f = asFact(v);
                    return (
                      <div key={k} style={{ display: "contents" }}>
                        <dt>{humanize(k, true)}</dt>
                        <dd>
                          <span className="fig">{formatValue(f.value) || "not found"}</span>
                          {f.sources.length ? (
                            <span className="sub">
                              {f.sources.map((src, i) => (
                                <span key={`${src.document_id}-${i}`}>
                                  {i ? ", " : ""}
                                  <Link to={`/app/documents/${src.document_id}${src.page ? `?page=${src.page}` : ""}`}>
                                    {src.filename}
                                    {src.page ? ` p.${src.page}` : ""}
                                  </Link>
                                </span>
                              ))}
                            </span>
                          ) : null}
                        </dd>
                      </div>
                    );
                  })}
                </dl>
              </div>
            </Panel>
          ) : null}
        </div>
      </div>
    </>
  );
}

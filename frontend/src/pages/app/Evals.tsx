/**
 * Evaluations: GET /v1/evals (every run with its metrics), pipelines compared on the same dataset, per-field
 * accuracy, retrieval Recall@K, and "Run pipeline A (free)" (POST /v1/evals/run, then polled until done).
 * Paid pipelines are shown but cannot be started from here: they need the owner's explicit OK.
 * Every number shown comes from a stored run; runs on generated data carry a SYNTHETIC label.
 */
import { useState } from "react";
import { errorMessage } from "../../api/client";
import { useCorrections, useEvalRuns, useRunEval } from "../../api/hooks/evals";
import type { EvalMetrics, EvalPipeline, EvalRunOut } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, HBar, LoadingRows, PageHead, Panel, Tag } from "../../components/ui";
import { formatCount, formatMoney, formatPercent, formatScore, formatSeconds, relativeTime } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

const PIPELINES: Record<string, { label: string; paid: boolean }> = {
  A: { label: "A. OCR only", paid: false },
  B: { label: "B. OCR + LLM", paid: true },
  C: { label: "C. VLM + LLM", paid: true },
  D: { label: "D. OCR + VLM on poor pages + checks", paid: true },
  "E-keyword": { label: "Keyword (BM25), free", paid: false },
  "E-hybrid": { label: "Hybrid (BM25 + embeddings)", paid: true },
  "E-hybrid-rerank": { label: "Hybrid + rerank", paid: true },
};

const pct = (x: number | null) => (x === null ? "–" : formatPercent(x));

/** The newest finished run for each pipeline on one dataset. */
export function latestByPipeline(runs: EvalRunOut[], dataset: string): EvalRunOut[] {
  const best = new Map<string, EvalRunOut>();
  for (const r of runs) {
    if (r.dataset !== dataset || r.status !== "done") continue;
    const prev = best.get(r.pipeline);
    if (!prev || r.created_at > prev.created_at) best.set(r.pipeline, r);
  }
  return [...best.values()].sort((a, b) => a.pipeline.localeCompare(b.pipeline));
}

function bestOf(rows: EvalRunOut[], key: keyof EvalMetrics): string | null {
  let top: EvalRunOut | null = null;
  for (const r of rows) {
    const v = r.metrics[key];
    if (v !== null && (top === null || v > (top.metrics[key] ?? -1))) top = r;
  }
  return top?.id ?? null;
}

function SyntheticTag({ run }: { run: EvalRunOut }) {
  return run.synthetic ? <Tag tone="ink">SYNTHETIC</Tag> : <Tag tone="ok">real documents</Tag>;
}

export default function Evals() {
  useTitle("Evaluations");
  const { can } = useCurrent();
  const notify = useToast();
  const runs = useEvalRuns();
  const corrections = useCorrections();
  const run = useRunEval();
  const [fieldRunId, setFieldRunId] = useState<string | null>(null);
  const admin = can("admin");
  const all = runs.data ?? [];
  const busy = all.some((r) => r.status === "queued" || r.status === "running");
  const invoiceRows = latestByPipeline(all, "invoices-synthetic");
  const searchRows = latestByPipeline(all, "questions-synthetic");
  const withFields = all.filter((r) => r.status === "done" && Object.keys(r.per_field).length);
  const fieldRun = withFields.find((r) => r.id === fieldRunId) ?? withFields[0] ?? null;
  const bestAcc = bestOf(invoiceRows, "field_accuracy");
  const bestRecall = bestOf(searchRows, "recall_at_5");

  function start(pipeline: EvalPipeline, dataset: "invoices-synthetic" | "questions-synthetic") {
    run.mutate(
      { dataset, pipeline },
      {
        onSuccess: () => notify(`Pipeline ${pipeline} started on ${dataset}.`, "good"),
        onError: (err) => notify(errorMessage(err), "bad"),
      },
    );
  }

  return (
    <>
      <PageHead
        title="Evaluations"
        sub="Pipelines scored on the same documents and the same answer key."
        right={
          admin ? (
            <>
              <Button busy={run.isPending} disabled={busy} onClick={() => start("A", "invoices-synthetic")}>
                Run pipeline A (free)
              </Button>
              <Button busy={run.isPending} disabled={busy} onClick={() => start("E-keyword", "questions-synthetic")}>
                Run keyword search eval (free)
              </Button>
              <Button variant="ink" aria-disabled="true" disabled title="Paid: needs your OK">
                Run B to D (paid, needs your OK)
              </Button>
            </>
          ) : null
        }
      />
      <p className="reason" style={{ borderColor: "var(--color-ink-2)" }}>
        <strong>Measured, not estimated.</strong> Every figure below comes from a stored run. Runs on the generated datasets are labelled
        SYNTHETIC: they show how the pipeline behaves on made-up invoices with planted errors, not on your documents. Paid pipelines (B, C, D,
        hybrid search) only run after the owner sets a spend cap and says yes.
      </p>
      {runs.isPending ? (
        <section className="panel">
          <LoadingRows />
        </section>
      ) : runs.isError ? (
        <section className="panel">
          <ErrorState title="Could not load evaluations" error={runs.error} onRetry={() => void runs.refetch()} />
        </section>
      ) : (
        <>
          <Panel title="Pipeline comparison" right={<span className="sub">invoices-synthetic</span>}>
            {invoiceRows.length === 0 ? (
              <EmptyState title="No finished invoice runs yet">{admin ? "Run pipeline A to get the first measured numbers. It is free." : "An admin can start the free pipeline A."}</EmptyState>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Pipeline</th>
                    <th>Cost type</th>
                    <th>Data</th>
                    <th className="num">Field accuracy</th>
                    <th className="num">Exact match per doc</th>
                    <th className="num">JSON valid</th>
                    <th className="num">Planted errors caught</th>
                    <th className="num">Clean docs sent to review</th>
                    <th className="num">p50 latency</th>
                    <th className="num">Cost per doc</th>
                  </tr>
                </thead>
                <tbody>
                  {invoiceRows.map((r) => {
                    const p = PIPELINES[r.pipeline];
                    return (
                      <tr key={r.id}>
                        <td className={r.id === bestAcc ? "best" : undefined}>
                          {p?.label ?? r.pipeline}
                          <span className="sub">
                            {formatCount(r.documents)} documents, {relativeTime(r.finished_at ?? r.created_at)}
                          </span>
                        </td>
                        <td>
                          <Tag tone={p?.paid ? "soft" : ""}>{p?.paid ? "paid" : "free"}</Tag>
                        </td>
                        <td>
                          <SyntheticTag run={r} />
                        </td>
                        <td className="num">{pct(r.metrics.field_accuracy)}</td>
                        <td className="num">{pct(r.metrics.exact_match)}</td>
                        <td className="num">{pct(r.metrics.json_validity)}</td>
                        <td className="num">{pct(r.metrics.error_catch_rate)}</td>
                        <td className="num">{pct(r.metrics.false_review_rate)}</td>
                        <td className="num">{formatSeconds(r.metrics.latency_p50_s)}</td>
                        <td className="num">{formatMoney(r.metrics.cost_per_doc_usd, { precise: true })}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Panel>
          <div className="grid2">
            <Panel
              title={fieldRun ? `Field accuracy, pipeline ${fieldRun.pipeline}` : "Field accuracy"}
              right={
                withFields.length > 1 ? (
                  <>
                    <label className="visually-hidden" htmlFor="field-run">
                      Run
                    </label>
                    <select id="field-run" className="chip" value={fieldRun?.id ?? ""} onChange={(e) => setFieldRunId(e.target.value)}>
                      {withFields.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.pipeline} on {r.dataset}, {relativeTime(r.created_at)}
                        </option>
                      ))}
                    </select>
                  </>
                ) : fieldRun ? (
                  <SyntheticTag run={fieldRun} />
                ) : null
              }
            >
              {fieldRun ? (
                <div className="body hbars">
                  {Object.entries(fieldRun.per_field)
                    .sort((a, b) => b[1] - a[1])
                    .map(([name, v]) => (
                      <HBar key={name} label={<span className="fig">{name}</span>} share={v} figure={formatPercent(v, 0)} />
                    ))}
                </div>
              ) : (
                <EmptyState title="No per-field scores yet" />
              )}
            </Panel>
            <Panel title="Search: Recall@K and citations" right={<span className="sub">questions-synthetic</span>}>
              {searchRows.length === 0 ? (
                <EmptyState title="No search runs yet">The keyword run is free.</EmptyState>
              ) : (
                <table className="table">
                  <thead>
                    <tr>
                      <th>Search</th>
                      <th className="num">Recall@1</th>
                      <th className="num">Recall@5</th>
                      <th className="num">Recall@10</th>
                      <th className="num">Citations right</th>
                    </tr>
                  </thead>
                  <tbody>
                    {searchRows.map((r) => (
                      <tr key={r.id}>
                        <td className={r.id === bestRecall ? "best" : undefined}>
                          {PIPELINES[r.pipeline]?.label ?? r.pipeline}
                          <span className="sub">
                            {formatCount(r.documents)} questions{r.synthetic ? ", SYNTHETIC" : ""}
                          </span>
                        </td>
                        <td className="num">{formatScore(r.metrics.recall_at_1)}</td>
                        <td className="num">{formatScore(r.metrics.recall_at_5)}</td>
                        <td className="num">{formatScore(r.metrics.recall_at_10)}</td>
                        <td className="num">{pct(r.metrics.citation_accuracy)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <div className="body">
                <p className="sub">
                  {corrections.data
                    ? `Human corrections recorded: ${formatCount(corrections.data.fields)} fields from ${formatCount(corrections.data.documents)} documents. Each one is a real answer-key entry for future runs.`
                    : "Human corrections from the review queue become eval data."}
                </p>
              </div>
            </Panel>
          </div>
          <Panel title="All runs" right={busy ? <span className="sub">a run is in progress, refreshing</span> : null}>
            {all.length === 0 ? (
              <EmptyState title="No runs yet" />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Started</th>
                    <th>Dataset</th>
                    <th>Pipeline</th>
                    <th>Status</th>
                    <th className="num">Items</th>
                    <th className="num">Field accuracy</th>
                    <th className="num">Recall@5</th>
                  </tr>
                </thead>
                <tbody>
                  {all.map((r) => (
                    <tr key={r.id}>
                      <td>{relativeTime(r.created_at)}</td>
                      <td>
                        {r.dataset} {r.synthetic ? <Tag tone="ink">SYNTHETIC</Tag> : null}
                      </td>
                      <td>{r.pipeline}</td>
                      <td>
                        <Tag tone={r.status === "done" ? "ok" : r.status === "failed" ? "fail" : ""}>{r.status}</Tag>
                        {r.error ? <span className="sub">{r.error}</span> : null}
                      </td>
                      <td className="num">{formatCount(r.documents)}</td>
                      <td className="num">{pct(r.metrics.field_accuracy)}</td>
                      <td className="num">{formatScore(r.metrics.recall_at_5)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </>
      )}
    </>
  );
}

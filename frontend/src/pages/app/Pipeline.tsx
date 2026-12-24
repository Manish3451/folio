/**
 * The live work queue: GET /v1/pipeline every 3 s draws one lane per in-flight state, plus today's totals.
 * Pick a card (?doc=) to see that document step by step from GET /v1/documents/{id}/events.
 */
import { Link, useSearchParams } from "react-router";
import { useDocument, useEvents } from "../../api/hooks/documents";
import { usePipeline } from "../../api/hooks/pipeline";
import type { EventOut, InFlightStatus, PipelineCard } from "../../api/types";
import { EmptyState, ErrorState, LoadingRows, PageHead, Panel, StatusChip, Tag, type Tone } from "../../components/ui";
import { formatCount, formatSeconds, humanize } from "../../lib/format";
import { STRATEGY_LABEL } from "../../lib/status";
import { useTitle } from "../../lib/useTitle";

const LANES: { key: InFlightStatus; label: string }[] = [
  { key: "queued", label: "Queued" },
  { key: "reading", label: "Reading" },
  { key: "classifying", label: "Classifying" },
  { key: "extracting", label: "Extracting" },
  { key: "verifying", label: "Verifying" },
];

/** One timeline row: what to call the step, and the tag beside it. */
export function describeEvent(e: EventOut): { label: string; tag: string; tone: Tone } {
  const page = typeof e.data.page === "number" ? e.data.page : null;
  const strategy = typeof e.data.strategy === "string" ? e.data.strategy : null;
  const failed = /fail|error/i.test(e.kind) || e.data.status === "failed";
  const label = page !== null && e.kind.startsWith("page") ? `Page ${page}` : humanize(e.kind.split(".")[0] ?? e.kind, true);
  if (failed) return { label, tag: "failed", tone: "fail" };
  if (strategy) return { label, tag: STRATEGY_LABEL[strategy] ?? strategy, tone: "" };
  if (e.data.status === "needs_review") return { label, tag: "needs review", tone: "fail" };
  const verb = e.kind.split(".")[1];
  return { label, tag: verb ? humanize(verb) : "done", tone: "ok" };
}

function Timeline({ id }: { id: string }) {
  const doc = useDocument(id);
  const live = !!doc.data && ["queued", "reading", "classifying", "extracting", "verifying"].includes(doc.data.status);
  const events = useEvents(id, live);
  return (
    <Panel title={`${doc.data?.filename ?? "Document"}, step by step`} right={doc.data ? <StatusChip status={doc.data.status} /> : null}>
      {events.isPending ? (
        <LoadingRows />
      ) : events.isError ? (
        <ErrorState error={events.error} onRetry={() => void events.refetch()} />
      ) : events.data.length === 0 ? (
        <EmptyState title="No steps yet">The worker has not picked this document up.</EmptyState>
      ) : (
        <ul className="steps">
          {events.data.map((e) => {
            const d = describeEvent(e);
            return (
              <li key={e.id}>
                <span>{d.label}</span>
                <Tag tone={d.tone}>{d.tag}</Tag>
                <span>
                  {e.message}
                  {e.actor_email ? <span className="sub">by {e.actor_email}</span> : null}
                </span>
                <span className="t">{e.duration_ms !== null ? formatSeconds(e.duration_ms / 1000) : ""}</span>
              </li>
            );
          })}
        </ul>
      )}
      <div className="body" style={{ paddingTop: 0 }}>
        <Link to={`/app/documents/${id}`}>Open the document</Link>
      </div>
    </Panel>
  );
}

function Card({ c, selected, onPick }: { c: PipelineCard; selected: boolean; onPick: () => void }) {
  return (
    <a
      className="stock job"
      href={`/app/pipeline?doc=${c.document_id}`}
      aria-current={selected}
      onClick={(e) => {
        e.preventDefault();
        onPick();
      }}
    >
      <b>{c.filename}</b>
      {c.page_count ? `page ${Math.min(c.pages_read + (c.status === "reading" ? 1 : 0), c.page_count)} of ${c.page_count}` : null}
    </a>
  );
}

export default function Pipeline() {
  useTitle("Pipeline");
  const view = usePipeline();
  const [params, setParams] = useSearchParams();
  const cards = LANES.flatMap((l) => view.data?.columns[l.key] ?? []);
  const selected = params.get("doc") ?? cards[0]?.document_id ?? null;
  const t = view.data?.today;

  return (
    <>
      <PageHead title="Pipeline" sub="Live view of the work queue. Each document moves left to right; a crash retries from the last saved step." />
      {view.isError ? (
        <section className="panel">
          <ErrorState title="Could not load the pipeline" error={view.error} onRetry={() => void view.refetch()} />
        </section>
      ) : (
        <section className="lanes" aria-label="Pipeline stages" aria-busy={view.isPending}>
          {LANES.map((l) => {
            const list = view.data?.columns[l.key] ?? [];
            return (
              <div className="lane" key={l.key}>
                <header>
                  <h2>{l.label}</h2>
                  <span>{list.length}</span>
                </header>
                {list.map((c) => (
                  <Card key={c.document_id} c={c} selected={c.document_id === selected} onPick={() => setParams({ doc: c.document_id }, { replace: true })} />
                ))}
              </div>
            );
          })}
          <div className="lane">
            <header>
              <h2>Finished today</h2>
              <span>{t ? formatCount(t.done + t.needs_review + t.failed) : ""}</span>
            </header>
            {t ? (
              <>
                <Link className="stock job" to="/app?status=done">
                  <b>{formatCount(t.done)} done</b>
                </Link>
                <Link className="stock job" to="/app/review">
                  <b>{formatCount(t.needs_review)} to review</b>
                </Link>
                {t.failed ? (
                  <Link className="stock job" to="/app?status=failed">
                    <b>{formatCount(t.failed)} failed</b>
                  </Link>
                ) : null}
              </>
            ) : null}
          </div>
        </section>
      )}
      <div className="grid-main">
        {selected ? (
          <Timeline id={selected} />
        ) : (
          <Panel title="Step by step">
            <EmptyState title="Nothing in flight">Pick a document from the inbox, or upload one, to watch it move through.</EmptyState>
          </Panel>
        )}
        <Panel title="Today">
          <div className="body">
            {t ? (
              <dl className="kv">
                <dt>Pages read</dt>
                <dd className="fig">{formatCount(t.pages)}</dd>
                <dt>Plain text</dt>
                <dd className="fig">{formatCount(t.text_pages)}</dd>
                <dt>OCR</dt>
                <dd className="fig">{formatCount(t.ocr_pages)}</dd>
                <dt>Vision model</dt>
                <dd className="fig">
                  {formatCount(t.vlm_pages)}
                  {view.data && !view.data.vlm_available ? " (paid, switched off)" : ""}
                </dd>
                <dt>Retries</dt>
                <dd className="fig">{formatCount(t.retries)}</dd>
                <dt>Median time</dt>
                <dd className="fig">{t.median_seconds !== null ? `${formatSeconds(t.median_seconds)} per document` : "–"}</dd>
              </dl>
            ) : (
              <LoadingRows rows={3} />
            )}
          </div>
        </Panel>
      </div>
    </>
  );
}

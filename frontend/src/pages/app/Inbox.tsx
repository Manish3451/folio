/**
 * Documents inbox: GET /v1/documents with ?status ?type ?days ?q (from the top-bar search) and a cursor.
 * The status chips show the server's real counts; the list refreshes itself while anything is in flight.
 */
import { Link, useSearchParams } from "react-router";
import { useDocuments } from "../../api/hooks/documents";
import { useSchemas } from "../../api/hooks/schemas";
import type { DocumentSummary, StatusCounts } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Button, EmptyState, ErrorState, LoadingRows, PageHead, StatusChip, Table } from "../../components/ui";
import { formatCount, humanize, relativeTime } from "../../lib/format";
import { STRATEGY_LABEL } from "../../lib/status";
import { useTitle } from "../../lib/useTitle";

const STATUS_TABS: { key: string; label: string; count: keyof StatusCounts }[] = [
  { key: "", label: "All", count: "all" },
  { key: "done", label: "Done", count: "done" },
  { key: "needs_review", label: "Needs review", count: "needs_review" },
  { key: "processing", label: "Processing", count: "processing" },
  { key: "failed", label: "Failed", count: "failed" },
];

function checksText(d: DocumentSummary): string {
  if (d.status === "failed") return d.error ?? "failed";
  if (d.duplicate_of && d.status !== "done") return "duplicate of an earlier upload";
  if (["queued", "reading", "classifying", "extracting", "verifying"].includes(d.status)) return "running";
  if (d.review_reasons.length) return d.review_reasons.join(", ");
  if (d.checks_total === 0) return "no checks";
  return `${d.checks_passed} of ${d.checks_total} passed`;
}

export default function Inbox() {
  useTitle("Documents");
  const { can } = useCurrent();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const type = params.get("type") ?? "";
  const days = params.get("days") ?? "";
  const q = params.get("q") ?? "";
  const schemas = useSchemas();
  const list = useDocuments({ status: status || undefined, type: type || undefined, q: q || undefined, days: days ? Number(days) : undefined });

  const counts = list.data?.pages[0]?.counts;
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const types = Array.from(new Set((schemas.data ?? []).filter((s) => s.is_active || !s.is_template).map((s) => s.doc_type)));

  function set(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  }

  const filtered = !!(status || type || days || q);

  return (
    <>
      <PageHead
        title="Documents"
        sub={q ? `Matching “${q}”, newest first.` : "Everything uploaded to this organisation, newest first."}
        right={
          can("reviewer") ? (
            <Link className="btn btn--ink sm" to="/app/upload">
              Upload
            </Link>
          ) : null
        }
      />
      <div className="filters" role="group" aria-label="Filter by status">
        {STATUS_TABS.map((t) => (
          <button key={t.key || "all"} type="button" className="chip" aria-pressed={status === t.key} onClick={() => set("status", t.key)}>
            {t.label}
            {counts ? ` ${formatCount(counts[t.count])}` : ""}
          </button>
        ))}
        <span style={{ flex: 1 }} />
        <label className="visually-hidden" htmlFor="f-type">
          Document type
        </label>
        <select id="f-type" className="chip" value={type} onChange={(e) => set("type", e.target.value)}>
          <option value="">Type: any</option>
          {types.map((t) => (
            <option key={t} value={t}>
              Type: {humanize(t)}
            </option>
          ))}
          <option value="unknown">Type: unknown</option>
        </select>
        <label className="visually-hidden" htmlFor="f-days">
          Received
        </label>
        <select id="f-days" className="chip" value={days} onChange={(e) => set("days", e.target.value)}>
          <option value="">Any time</option>
          <option value="1">Last 24 hours</option>
          <option value="7">Last 7 days</option>
          <option value="30">Last 30 days</option>
          <option value="90">Last 90 days</option>
        </select>
        {q ? (
          <button type="button" className="chip" onClick={() => set("q", "")}>
            Clear search “{q}”
          </button>
        ) : null}
      </div>
      <section className="panel">
        {list.isPending ? (
          <LoadingRows />
        ) : list.isError ? (
          <ErrorState title="Could not load documents" error={list.error} onRetry={() => void list.refetch()} />
        ) : items.length === 0 ? (
          filtered ? (
            <EmptyState title="Nothing matches these filters">Try another status, type or time range.</EmptyState>
          ) : (
            <EmptyState
              title="No documents yet"
              action={
                can("reviewer") ? (
                  <Link className="btn btn--card sm" to="/app/upload">
                    Upload a file
                  </Link>
                ) : undefined
              }
            >
              Upload an invoice to see it read and checked.
            </EmptyState>
          )
        ) : (
          <Table
            caption="Documents"
            columns={[{ label: "File" }, { label: "Type" }, { label: "Status" }, { label: "Checks" }, { label: "Read with" }, { label: "Received" }]}
          >
            {items.map((d) => (
              <tr key={d.id}>
                <td>
                  <Link to={`/app/documents/${d.id}`}>{d.filename}</Link>
                  {d.page_count ? <span className="sub">{d.page_count === 1 ? "1 page" : `${d.page_count} pages`}</span> : null}
                </td>
                <td>{d.doc_type ? humanize(d.doc_type, true) : <span className="muted">–</span>}</td>
                <td>
                  <StatusChip status={d.status} />
                </td>
                <td>{checksText(d)}</td>
                <td>{d.strategies.map((s) => STRATEGY_LABEL[s] ?? s).join(", ")}</td>
                <td title={d.created_at}>{relativeTime(d.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
      {list.hasNextPage ? (
        <div>
          <Button onClick={() => void list.fetchNextPage()} busy={list.isFetchingNextPage}>
            Load more
          </Button>
        </div>
      ) : null}
    </>
  );
}

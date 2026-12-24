/**
 * Review queue: GET /v1/review (reason tabs with counts) on the left, one item on the right
 * (GET /v1/review/{id}): the failed check, the page with the failing field's box, inline corrections,
 * then POST /v1/review/{id} with approve / correct / reject. Every correction is saved for evaluations.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import { usePage } from "../../api/hooks/documents";
import { useAssign, useDecide, useReviewItem, useReviewQueue } from "../../api/hooks/review";
import type { ReviewDecision, ReviewItemDetail } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { CheckList } from "../../components/CheckList";
import { fieldFails } from "../../components/FieldList";
import { PageViewer, type OverlayBox } from "../../components/PageViewer";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, LoadingRows, Panel, PageHead, Tag } from "../../components/ui";
import { correctionRows, parseCorrection } from "../../lib/corrections";
import { formatCount, humanize, waitingFor } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

/** What to tell the reviewer when no check failed: the item came from classification, a page, or a person. */
const NO_CHECK_TEXT: Partial<Record<string, string>> = {
  "unknown type": "Folio could not match this document to any of your document types, so no fields were pulled out. Approve to keep it as unknown, or reject it.",
  "low quality page": "A page was read badly and no better reader is switched on. Look at the page before trusting it.",
};

function Detail({ item, onDone }: { item: ReviewItemDetail; onDone: () => void }) {
  const { me, can } = useCurrent();
  const notify = useToast();
  const decide = useDecide(item.id);
  const assign = useAssign(item.id);
  const doc = item.document;
  const fields = useMemo(() => doc?.extraction?.fields ?? [], [doc]);
  const checks = useMemo(() => doc?.extraction?.checks ?? [], [doc]);
  const rows = useMemo(() => correctionRows(item.failed_checks, fields), [item.failed_checks, fields]);
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(rows.map((r) => [r.path, r.initial])));
  const [note, setNote] = useState(item.note);
  const focusField = rows.find((r) => r.field?.box)?.field ?? fields.find((f) => fieldFails(f, checks)) ?? null;
  const [selected, setSelected] = useState<string | null>(focusField?.id ?? null);
  const [pageNumber, setPageNumber] = useState(focusField?.page ?? 1);
  const page = usePage(doc?.id, doc?.pages.length ? pageNumber : undefined);

  const changes = rows
    .filter((r) => (values[r.path] ?? r.initial).trim() !== r.current.trim())
    .map((r) => ({ path: r.path, value: parseCorrection(values[r.path] ?? r.initial, r.field?.value) }));
  const canAct = can("reviewer") && item.status === "open";

  function send(body: ReviewDecision, done: string) {
    decide.mutate(body, {
      onSuccess: () => {
        notify(done, "good");
        onDone();
      },
      onError: (err) => notify(errorMessage(err), "bad"),
    });
  }

  const boxes: OverlayBox[] = fields
    .filter((f) => f.page === pageNumber && f.box)
    .map((f) => ({ key: f.id, box: f.box, label: f.path, fail: fieldFails(f, checks) }));
  const assignedToMe = item.assigned_to?.id === me.user.id;
  const single = changes.length === 1 ? changes[0] : undefined;

  return (
    <Panel
      title={doc ? <Link to={`/app/documents/${doc.id}`}>{item.title}</Link> : item.case ? <Link to={`/app/cases/${item.case.id}`}>{item.title}</Link> : item.title}
      right={
        <span className="sub">
          {item.assigned_to ? (assignedToMe ? "assigned to you" : `assigned to ${item.assigned_to.name || item.assigned_to.email}`) : "not assigned"}{" "}
          {canAct && !assignedToMe ? (
            <button type="button" className="linklike" disabled={assign.isPending} onClick={() => assign.mutate({ user_id: me.user.id })}>
              take it
            </button>
          ) : null}
        </span>
      }
    >
      <div className="body" style={{ display: "grid", gap: "var(--space-md)" }}>
        {item.failed_checks.length ? (
          item.failed_checks.map((c) => (
            <div className="reason" key={c.name}>
              <strong>{humanize(c.reason ?? c.kind, true)} failed.</strong> {c.message}
            </div>
          ))
        ) : (
          <div className="reason" style={{ borderColor: "var(--color-ink-2)" }}>
            <strong>{item.reasons.length ? item.reasons.map((r) => humanize(r, true)).join(", ") : "Sent to review by a person"}.</strong>{" "}
            {item.note || item.reasons.map((r) => NO_CHECK_TEXT[r]).find(Boolean) || item.subtitle}
          </div>
        )}
        {doc && doc.pages.length ? (
          <PageViewer
            page={page.data}
            loading={page.isPending}
            filename={doc.filename}
            pageNumber={pageNumber}
            pageCount={doc.page_count ?? doc.pages.length}
            onPage={setPageNumber}
            boxes={boxes}
            selected={selected}
            onSelect={setSelected}
            note="Dashed boxes failed a check"
          />
        ) : null}
        {item.case ? (
          <section className="panel">
            <CheckList checks={item.case.checks.filter((c) => c.status !== "pass")} />
          </section>
        ) : null}
        {rows.length ? (
          <div className="form">
            {rows.map((r) => {
              const id = `fix-${r.path}`;
              const changed = (values[r.path] ?? r.initial).trim() !== r.current.trim();
              return (
                <div className={`field${r.expected !== null ? " bad" : ""}`} key={r.path}>
                  <label htmlFor={id}>{r.path}</label>
                  <input
                    id={id}
                    value={values[r.path] ?? r.initial}
                    disabled={!canAct}
                    aria-describedby={`${id}-hint`}
                    onFocus={() => r.field && setSelected(r.field.id)}
                    onChange={(e) => setValues((v) => ({ ...v, [r.path]: e.target.value }))}
                  />
                  <span className="hint" id={`${id}-hint`}>
                    {r.field?.page ? `Read from page ${r.field.page}` : "Not found on the page"}
                    {r.field?.quote ? `: “${r.field.quote}”` : ""}
                    {r.current ? `. The document says ${r.current}` : ""}
                    {r.expected !== null ? `. Expected ${r.expected} from the other fields` : ""}.
                    {changed ? " Will be corrected." : ""}
                  </span>
                </div>
              );
            })}
          </div>
        ) : null}
        <div className="field">
          <label htmlFor="review-note">Note (optional)</label>
          <input
            id="review-note"
            value={note}
            disabled={!canAct}
            maxLength={2000}
            placeholder="e.g. vendor confirmed the total by phone"
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
      </div>
      {canAct ? (
        <div className="decide">
          {changes.length ? (
            <Button variant="ink" busy={decide.isPending} onClick={() => send({ action: "correct", corrections: changes, note }, "Corrected and approved.")}>
              {single ? `Correct ${single.path} to ${String(single.value)} and approve` : `Correct ${changes.length} fields and approve`}
            </Button>
          ) : null}
          <Button variant={changes.length ? "card" : "ink"} busy={decide.isPending} onClick={() => send({ action: "approve", note }, "Approved as read.")}>
            Approve as read
          </Button>
          <Button variant="danger" busy={decide.isPending} onClick={() => send({ action: "reject", note }, "Rejected.")}>
            Reject
          </Button>
        </div>
      ) : (
        <div className="decide">
          <span className="sub">{item.status !== "open" ? `This item was ${item.status}.` : "Your role can read the queue but not decide."}</span>
        </div>
      )}
    </Panel>
  );
}

export default function Review() {
  useTitle("Review queue");
  const { id } = useParams();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const reason = params.get("reason");
  const queue = useReviewQueue(reason);
  const items = queue.data?.pages.flatMap((p) => p.items) ?? [];
  const counts = queue.data?.pages[0]?.counts;
  const selectedId = id ?? items[0]?.id;
  const item = useReviewItem(selectedId);

  // Remember the "All" counts so reason tabs keep their numbers while one reason is filtered.
  const [allCounts, setAllCounts] = useState(counts);
  useEffect(() => {
    if (!reason && counts) setAllCounts(counts);
  }, [reason, counts]);
  const tabCounts = allCounts ?? counts;

  function next() {
    const idx = items.findIndex((i) => i.id === selectedId);
    const after = items[idx + 1] ?? items[idx - 1];
    nav(after && after.id !== selectedId ? `/app/review/${after.id}${reason ? `?reason=${encodeURIComponent(reason)}` : ""}` : "/app/review");
  }

  return (
    <>
      <PageHead title="Review queue" sub="Documents a check stopped. Fix the value, approve, or reject. Every change is saved for evaluations." />
      <div className="filters" role="group" aria-label="Filter by reason">
        <button type="button" className="chip" aria-pressed={!reason} onClick={() => setParams({}, { replace: true })}>
          All{tabCounts ? ` ${formatCount(tabCounts.all)}` : ""}
        </button>
        {Object.entries(tabCounts?.by_reason ?? {})
          .filter(([, n]) => n > 0)
          .map(([r, n]) => (
            <button key={r} type="button" className="chip" aria-pressed={reason === r} onClick={() => setParams({ reason: r }, { replace: true })}>
              {humanize(r, true)} {formatCount(n)}
            </button>
          ))}
      </div>
      <div className="viewer">
        <section className="panel" aria-label="Open items">
          {queue.isPending ? (
            <LoadingRows />
          ) : queue.isError ? (
            <ErrorState title="Could not load the queue" error={queue.error} onRetry={() => void queue.refetch()} />
          ) : items.length === 0 ? (
            <EmptyState title="Nothing to review">{reason ? `No open items for “${reason}”.` : "Every document passed its checks or has been decided."}</EmptyState>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Why</th>
                  <th>Waiting</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it) => (
                  <tr key={it.id} aria-selected={it.id === selectedId}>
                    <td>
                      <Link to={`/app/review/${it.id}${reason ? `?reason=${encodeURIComponent(reason)}` : ""}`}>{it.title}</Link>
                      <span className="sub">{it.subtitle}</span>
                    </td>
                    <td>
                      <span style={{ display: "inline-flex", gap: "var(--space-2xs)", flexWrap: "wrap" }}>
                        {it.reasons.length ? it.reasons.map((r) => <Tag key={r} tone="fail">{r}</Tag>) : <Tag>sent by a person</Tag>}
                      </span>
                    </td>
                    <td>{waitingFor(it.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {queue.hasNextPage ? (
            <div className="body">
              <Button onClick={() => void queue.fetchNextPage()} busy={queue.isFetchingNextPage}>
                Load more
              </Button>
            </div>
          ) : null}
        </section>
        {selectedId ? (
          item.isPending ? (
            <section className="panel">
              <LoadingRows rows={6} />
            </section>
          ) : item.isError ? (
            <section className="panel">
              <ErrorState title="Could not load this item" error={item.error} onRetry={() => void item.refetch()} />
            </section>
          ) : (
            <Detail key={item.data.id} item={item.data} onDone={next} />
          )
        ) : null}
      </div>
    </>
  );
}

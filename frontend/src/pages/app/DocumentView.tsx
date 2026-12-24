/**
 * The document viewer, the hero screen:
 *
 *   GET /v1/documents/{id}          fields, checks, pages + their strategy
 *   GET /v1/documents/{id}/pages/n  page image + size        ─▶ PageViewer draws every field's box (0..1)
 *   click a field ◀────────────────────────────────────────▶ click a box   (same selection, both sides)
 *
 * Actions: Download JSON (/json), Send to review (/review), Reprocess (/reprocess).
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import { downloadDocumentJson, isInFlight, useDocument, usePage, useReprocess, useSendToReview } from "../../api/hooks/documents";
import { useCurrent } from "../../auth/current";
import { CheckList } from "../../components/CheckList";
import { Dialog } from "../../components/Dialog";
import { FieldList, fieldFails } from "../../components/FieldList";
import { PageViewer, type OverlayBox } from "../../components/PageViewer";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, Field, LoadingRows, PageHead, Panel, StatusChip, Tag } from "../../components/ui";
import { formatMoney, formatScore, formatSeconds, formatValue, humanize } from "../../lib/format";
import { STRATEGY_LABEL } from "../../lib/status";
import { useTitle } from "../../lib/useTitle";

export default function DocumentView() {
  const { id } = useParams();
  const nav = useNavigate();
  const notify = useToast();
  const { can } = useCurrent();
  const [params, setParams] = useSearchParams();
  const doc = useDocument(id);
  const pageNumber = Math.max(1, Number(params.get("page") ?? "1") || 1);
  const page = usePage(id, doc.data?.pages.length ? pageNumber : undefined);
  const [selected, setSelected] = useState<string | null>(null);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [note, setNote] = useState("");
  const [downloading, setDownloading] = useState(false);
  const sendToReview = useSendToReview(id ?? "");
  const reprocess = useReprocess(id ?? "");
  useTitle(doc.data?.filename ?? "Document");

  const ex = doc.data?.extraction ?? null;
  const fields = useMemo(() => ex?.fields ?? [], [ex]);
  const checks = useMemo(() => ex?.checks ?? [], [ex]);

  // Pre-select the first field on this page (or the first failing one) once data arrives.
  useEffect(() => {
    if (selected || !fields.length) return;
    const first = fields.find((f) => fieldFails(f, checks)) ?? fields.find((f) => f.page === pageNumber) ?? fields[0];
    if (first) setSelected(first.id);
  }, [fields, checks, selected, pageNumber]);

  const boxes: OverlayBox[] = fields
    .filter((f) => f.page === pageNumber && f.box)
    .map((f) => ({ key: f.id, box: f.box, label: f.path, fail: fieldFails(f, checks) }));

  function goPage(n: number) {
    const next = new URLSearchParams(params);
    next.set("page", String(n));
    setParams(next, { replace: true });
  }

  function select(fieldId: string) {
    setSelected(fieldId);
    const f = fields.find((x) => x.id === fieldId);
    if (f?.page && f.page !== pageNumber) goPage(f.page);
  }

  if (doc.isPending)
    return (
      <section className="panel">
        <LoadingRows rows={6} />
      </section>
    );
  if (doc.isError)
    return (
      <section className="panel">
        <ErrorState title="Could not load this document" error={doc.error} onRetry={() => void doc.refetch()} />
      </section>
    );
  const d = doc.data;
  const pageCount = d.page_count ?? d.pages.length;
  const passed = checks.filter((c) => c.status === "pass").length;
  const warned = checks.filter((c) => c.status === "warn").length;
  const failed = checks.filter((c) => c.status === "fail").length;

  const subParts = [
    d.doc_type ? humanize(d.doc_type, true) : "Type not known yet",
    pageCount ? (pageCount === 1 ? "1 page" : `${pageCount} pages`) : null,
    d.strategies.length ? `read with ${d.strategies.map((s) => STRATEGY_LABEL[s] ?? s).join(" and ")}` : null,
  ].filter(Boolean);

  async function download() {
    setDownloading(true);
    try {
      await downloadDocumentJson(d.id, `${d.filename.replace(/\.[^.]+$/, "")}.json`);
    } catch (err) {
      notify(errorMessage(err), "bad");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <>
      <PageHead
        crumbs={
          <>
            <Link to="/app">Documents</Link>
            {d.case_id ? (
              <>
                {" / "}
                <Link to={`/app/cases/${d.case_id}`}>Case</Link>
              </>
            ) : null}{" "}
            / {d.filename}
          </>
        }
        title={d.filename}
        sub={`${subParts.join(", ")}. Click a field to see its box on the page.`}
        right={
          <>
            <StatusChip status={d.status} />
            <Button onClick={() => void download()} busy={downloading} disabled={!ex}>
              Download JSON
            </Button>
            {d.review_item_id ? (
              <Link className="btn btn--card sm" to={`/app/review/${d.review_item_id}`}>
                Open its review
              </Link>
            ) : can("reviewer") ? (
              <Button onClick={() => setReviewOpen(true)} disabled={isInFlight(d.status)}>
                Send to review
              </Button>
            ) : null}
            {can("reviewer") ? (
              <Button
                busy={reprocess.isPending}
                disabled={isInFlight(d.status)}
                onClick={() =>
                  reprocess.mutate(undefined, {
                    onSuccess: () => notify("Queued to read again.", "good"),
                    onError: (err) => notify(errorMessage(err), "bad"),
                  })
                }
              >
                Reprocess
              </Button>
            ) : null}
          </>
        }
      />
      {d.status === "failed" ? (
        <p className="reason" role="alert">
          <strong>Could not read this file.</strong> {d.error ?? "The pipeline stopped."}
        </p>
      ) : null}
      {d.duplicate_of ? (
        <p className="note">
          Same content as an <Link to={`/app/documents/${d.duplicate_of}`}>earlier upload</Link>.
        </p>
      ) : null}
      <div className="viewer">
        {d.pages.length ? (
          <PageViewer
            page={page.data}
            loading={page.isPending}
            filename={d.filename}
            pageNumber={pageNumber}
            pageCount={pageCount}
            onPage={goPage}
            boxes={boxes}
            selected={selected}
            onSelect={select}
          />
        ) : (
          <section className="pagebox" aria-label="Original page">
            <EmptyState title={isInFlight(d.status) ? "Reading the pages…" : "No pages"}>
              {isInFlight(d.status) ? "This view fills in as each step finishes." : "Nothing was read from this file."}
            </EmptyState>
          </section>
        )}
        <div style={{ display: "grid", gap: "var(--space-lg)" }}>
          <Panel
            title="Extracted fields"
            right={
              ex ? (
                <span className="sub">
                  schema {ex.doc_type} v{ex.schema_version}, {ex.pipeline}, cost {formatMoney(ex.cost_usd, { precise: true })}
                </span>
              ) : null
            }
          >
            {!ex ? (
              <EmptyState title={isInFlight(d.status) ? "Not extracted yet" : "No extraction"}>
                {isInFlight(d.status) ? `Now: ${humanize(d.status)}.` : d.doc_type === "unknown" ? "The type is unknown, so no schema was applied." : null}
              </EmptyState>
            ) : fields.length === 0 ? (
              <EmptyState title="No fields found">The schema matched, but no value was found with proof on the page.</EmptyState>
            ) : (
              <FieldList fields={fields} checks={checks} selected={selected} onSelect={select} />
            )}
          </Panel>
          {ex ? (
            <Panel title="Checks" right={<span className="sub">{`${passed} passed${failed ? `, ${failed} failed` : ""}${warned ? `, ${warned} warning${warned > 1 ? "s" : ""}` : ""}`}</span>}>
              {checks.length ? <CheckList checks={checks} /> : <EmptyState title="No checks ran" />}
            </Panel>
          ) : null}
          {ex && (ex.dropped.length || ex.validation_errors.length || ex.warnings.length) ? (
            <Panel title="Thrown away and warnings">
              <ul className="checklist">
                {ex.dropped.map((x, i) => (
                  <li key={`d${i}`}>
                    <Tag tone="soft">dropped</Tag>
                    <span>
                      <span className="fig">{x.path}</span> = {formatValue(x.value)}
                      <span className="sub">
                        {x.reason}
                        {x.quote ? `; quote “${x.quote}”` : ""}
                      </span>
                    </span>
                  </li>
                ))}
                {ex.validation_errors.map((x, i) => (
                  <li key={`v${i}`}>
                    <Tag tone="fail">schema</Tag>
                    <span>{x}</span>
                  </li>
                ))}
                {ex.warnings.map((x, i) => (
                  <li key={`w${i}`}>
                    <Tag tone="warn">warn</Tag>
                    <span>{x}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
          {d.pages.length ? (
            <Panel title="How each page was read">
              <ul className="checklist">
                {d.pages.map((p) => (
                  <li key={p.number}>
                    <Tag tone={p.low_quality ? "fail" : ""}>{STRATEGY_LABEL[p.strategy] ?? p.strategy}</Tag>
                    <span>
                      <button type="button" className="linklike" onClick={() => goPage(p.number)}>
                        Page {p.number}
                      </button>
                      {p.low_quality ? " · low quality" : ""}
                      <span className="sub">
                        {p.strategy_reason || "no reason recorded"}; mean confidence {formatScore(p.mean_confidence)}
                        {p.angle ? `, tilt ${p.angle.toFixed(1)}° fixed` : ""}, {formatSeconds(p.seconds)}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
          {ex ? (
            <Panel title="Document type">
              <div className="body">
                <dl className="kv">
                  <dt>Type</dt>
                  <dd>
                    {humanize(ex.classification.doc_type, true)} ({formatScore(ex.classification.confidence)}, {ex.classification.method})
                  </dd>
                  <dt>Why</dt>
                  <dd>{ex.classification.reason || "–"}</dd>
                  <dt>Took</dt>
                  <dd className="fig">{formatSeconds(ex.seconds)}</dd>
                </dl>
              </div>
            </Panel>
          ) : null}
        </div>
      </div>
      <Dialog
        open={reviewOpen}
        onClose={() => setReviewOpen(false)}
        title="Send to review"
        footer={
          <>
            <Button onClick={() => setReviewOpen(false)}>Cancel</Button>
            <Button
              variant="ink"
              busy={sendToReview.isPending}
              onClick={() =>
                sendToReview.mutate(note, {
                  onSuccess: (item) => {
                    setReviewOpen(false);
                    nav(`/app/review/${item.id}`);
                  },
                  onError: (err) => notify(errorMessage(err), "bad"),
                })
              }
            >
              Send to review
            </Button>
          </>
        }
      >
        <p>A person will look at {d.filename} in the review queue, even though its checks passed.</p>
        <Field label="Note (optional)" hint="What should the reviewer look at?">
          <textarea value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </Dialog>
    </>
  );
}

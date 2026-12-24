/**
 * Analytics: GET /v1/analytics?days=14|90. KPI tiles, documents per day (processed vs sent to review),
 * why documents went to review, per-type table and pages read per strategy. Every number is a stored count.
 */
import { useSearchParams } from "react-router";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAnalytics } from "../../api/hooks/analytics";
import type { AnalyticsDay } from "../../api/types";
import { EmptyState, ErrorState, HBar, LoadingRows, PageHead, Panel } from "../../components/ui";
import { formatCount, formatDay, formatMoney, formatPercent, formatSeconds, humanize } from "../../lib/format";
import { STRATEGY_LABEL } from "../../lib/status";
import { useTitle } from "../../lib/useTitle";

const INK = "var(--color-ink-2)";
const REV = "var(--color-rule-2)";

function PerDayTooltip({ active, payload }: { active?: boolean; payload?: { payload: AnalyticsDay }[] }) {
  const d = payload?.[0]?.payload;
  if (!active || !d) return null;
  return (
    <div className="stock" style={{ padding: "var(--space-xs) var(--space-sm)", fontSize: "var(--text-xs)" }}>
      <strong>{formatDay(d.day)}</strong>
      <div>{formatCount(d.processed)} processed</div>
      <div>{formatCount(d.to_review)} sent to review</div>
    </div>
  );
}

function PerDay({ days }: { days: AnalyticsDay[] }) {
  const empty = days.every((d) => d.processed === 0 && d.to_review === 0);
  if (empty) return <EmptyState title="No documents in this period" />;
  return (
    <>
      <div style={{ height: 220 }} role="img" aria-label={`Documents per day over ${days.length} days: processed and sent to review`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={days} barGap={2} barCategoryGap="18%" margin={{ top: 8, right: 0, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} stroke="var(--color-rule)" />
            <XAxis
              dataKey="day"
              tickFormatter={formatDay}
              tick={{ fontSize: 12, fill: "var(--color-muted)", fontFamily: "var(--font-outlier)" }}
              tickLine={false}
              axisLine={{ stroke: "var(--color-rule-2)" }}
              minTickGap={24}
            />
            <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "var(--color-muted)", fontFamily: "var(--font-outlier)" }} tickLine={false} axisLine={false} />
            <Tooltip content={<PerDayTooltip />} cursor={{ fill: "var(--color-paper-2)" }} />
            <Bar dataKey="processed" name="processed" fill={INK} radius={[4, 4, 0, 0]} />
            <Bar dataKey="to_review" name="sent to review" fill={REV} radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="states">
        <summary>Show as a table</summary>
        <table className="table">
          <thead>
            <tr>
              <th>Day</th>
              <th className="num">Processed</th>
              <th className="num">Sent to review</th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.day}>
                <td>{formatDay(d.day)}</td>
                <td className="num">{formatCount(d.processed)}</td>
                <td className="num">{formatCount(d.to_review)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}

export default function Analytics() {
  const [params, setParams] = useSearchParams();
  const days = params.get("days") === "90" ? 90 : 14;
  useTitle("Analytics");
  const a = useAnalytics(days);
  const strategies = Object.entries(a.data?.strategies ?? {}) as [string, number][];
  const totalPages = strategies.reduce((s, [, n]) => s + n, 0);

  return (
    <>
      <PageHead
        title="Analytics"
        sub={`Last ${days} days.`}
        right={
          <div className="filters" role="group" aria-label="Period">
            {[14, 90].map((n) => (
              <button key={n} type="button" className="chip" aria-pressed={days === n} onClick={() => setParams(n === 14 ? {} : { days: String(n) }, { replace: true })}>
                {n} days
              </button>
            ))}
          </div>
        }
      />
      {a.isPending ? (
        <section className="panel">
          <LoadingRows rows={6} />
        </section>
      ) : a.isError ? (
        <section className="panel">
          <ErrorState title="Could not load analytics" error={a.error} onRetry={() => void a.refetch()} />
        </section>
      ) : (
        <>
          <div className="stats">
            <div>
              <b>{formatCount(a.data.documents)}</b>
              <span>documents</span>
            </div>
            <div>
              <b>{formatPercent(a.data.straight_through_rate)}</b>
              <span>straight through, no person</span>
            </div>
            <div>
              <b>{formatPercent(a.data.review_rate)}</b>
              <span>sent to review</span>
            </div>
            <div>
              <b>{formatSeconds(a.data.median_seconds)}</b>
              <span>median time to done{a.data.p95_seconds !== null ? `, p95 ${formatSeconds(a.data.p95_seconds)}` : ""}</span>
            </div>
          </div>
          <div className="grid-main">
            <Panel
              title="Documents per day"
              right={
                <span className="legend">
                  <span>processed</span>
                  <span className="rev">sent to review</span>
                </span>
              }
            >
              <div className="body">
                <PerDay days={a.data.per_day} />
              </div>
            </Panel>
            <Panel title="Why documents went to review">
              {a.data.reasons.length ? (
                <div className="body hbars">
                  {a.data.reasons.map((r) => (
                    <HBar key={r.reason} label={`${humanize(r.reason, true)} (${formatCount(r.count)})`} share={r.share} figure={formatPercent(r.share, 0)} />
                  ))}
                </div>
              ) : (
                <EmptyState title="Nothing went to review" />
              )}
            </Panel>
          </div>
          <div className="grid-main">
            <section className="panel" aria-label="By document type">
              {a.data.by_type.length ? (
                <table className="table">
                  <thead>
                    <tr>
                      <th>Document type</th>
                      <th className="num">Documents</th>
                      <th className="num">Straight through</th>
                      <th className="num">p50 latency</th>
                      <th className="num">p95 latency</th>
                      <th className="num">Cost per doc</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.data.by_type.map((t) => (
                      <tr key={t.doc_type}>
                        <td>{humanize(t.doc_type, true)}</td>
                        <td className="num">{formatCount(t.documents)}</td>
                        <td className="num">{formatPercent(t.straight_through)}</td>
                        <td className="num">{formatSeconds(t.p50_seconds)}</td>
                        <td className="num">{formatSeconds(t.p95_seconds)}</td>
                        <td className="num">{formatMoney(t.cost_per_doc_usd, { precise: true })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <EmptyState title="No documents by type yet" />
              )}
            </section>
            <Panel title="Pages per reader">
              {totalPages ? (
                <div className="body hbars">
                  {strategies.map(([s, n]) => (
                    <HBar key={s} label={`${STRATEGY_LABEL[s] ?? s} (${formatCount(n)})`} share={n / totalPages} figure={formatPercent(n / totalPages, 0)} />
                  ))}
                </div>
              ) : (
                <EmptyState title="No pages read yet" />
              )}
            </Panel>
          </div>
        </>
      )}
    </>
  );
}

/** Cases list (GET /v1/cases) and "New case" (POST /v1/cases), which opens the new case. */
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessage } from "../../api/client";
import { useCases, useCreateCase } from "../../api/hooks/cases";
import type { CaseKind, CaseSummary } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Dialog } from "../../components/Dialog";
import { Button, EmptyState, ErrorState, Field, LoadingRows, PageHead, Table, Tag } from "../../components/ui";
import { formatCount, humanize, relativeTime } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

export function caseTone(s: CaseSummary["status"]): "ok" | "fail" | "" {
  return s === "done" ? "ok" : s === "needs_review" ? "fail" : "";
}

export default function Cases() {
  useTitle("Cases");
  const { can } = useCurrent();
  const nav = useNavigate();
  const cases = useCases();
  const create = useCreateCase();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<CaseKind>("insurance_claim");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const c = await create.mutateAsync({ kind, title: title.trim() });
    setOpen(false);
    nav(`/app/cases/${c.id}`);
  }

  return (
    <>
      <PageHead
        title="Cases"
        sub="Documents that belong together, checked against each other: a claim form, its policy, invoices and reports."
        right={
          can("reviewer") ? (
            <Button variant="ink" onClick={() => setOpen(true)}>
              New case
            </Button>
          ) : null
        }
      />
      <section className="panel">
        {cases.isPending ? (
          <LoadingRows />
        ) : cases.isError ? (
          <ErrorState title="Could not load cases" error={cases.error} onRetry={() => void cases.refetch()} />
        ) : cases.data.length === 0 ? (
          <EmptyState title="No cases yet" action={can("reviewer") ? <Button onClick={() => setOpen(true)}>Make a case</Button> : undefined}>
            A case groups the documents of one claim so their policy numbers, dates and amounts are checked together.
          </EmptyState>
        ) : (
          <Table
            caption="Cases"
            columns={[{ label: "Case" }, { label: "Status" }, { label: "Documents", num: true }, { label: "Pages", num: true }, { label: "Checks" }, { label: "Updated" }]}
          >
            {cases.data.map((c) => (
              <tr key={c.id}>
                <td>
                  <Link to={`/app/cases/${c.id}`}>{c.title}</Link>
                  <span className="sub">{humanize(c.kind, true)}</span>
                </td>
                <td>
                  <Tag tone={caseTone(c.status)}>{humanize(c.status)}</Tag>
                </td>
                <td className="num">{formatCount(c.documents)}</td>
                <td className="num">{formatCount(c.pages)}</td>
                <td>
                  {c.checks_passed} passed
                  {c.checks_failed ? `, ${c.checks_failed} failed` : ""}
                </td>
                <td>{relativeTime(c.updated_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
      <Dialog open={open} onClose={() => setOpen(false)} title="New case">
        <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
          <Field label="Case type">
            <select value={kind} onChange={(e) => setKind(e.target.value as CaseKind)}>
              <option value="insurance_claim">Insurance claim</option>
              <option value="invoice_batch">Invoice batch</option>
            </select>
          </Field>
          <Field label="Case name" error={create.isError ? errorMessage(create.error) : null}>
            <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={300} placeholder="e.g. CLM-2026-0418, burst pipe" />
          </Field>
          <div style={{ display: "flex", gap: "var(--space-sm)", justifyContent: "flex-end" }}>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="ink" type="submit" busy={create.isPending}>
              Make the case
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}

/**
 * Verification rules per document type (GET /v1/rules?doc_type=), switched on/off and edited with PUT,
 * added with POST (form drawn from GET /v1/rules/catalog params_schema), and a dry run:
 * POST /v1/rules/test shows what a rule would change on the last 200 documents, saving nothing.
 */
import { useState } from "react";
import { Link } from "react-router";
import { ApiError, errorMessage } from "../../api/client";
import { useDeleteRule, useRuleCatalog, useRules, useSaveRule, useTestRule } from "../../api/hooks/rules";
import { useSchemas } from "../../api/hooks/schemas";
import type { RuleIn, RuleOut, RuleTestResult } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Dialog } from "../../components/Dialog";
import { ParamsForm, defaultParams } from "../../components/ParamsForm";
import { Tabs } from "../../components/Tabs";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, Field, LoadingRows, PageHead, Panel } from "../../components/ui";
import { formatPercent, humanize } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

function paramsText(params: Record<string, unknown>): string {
  return Object.entries(params)
    .map(([k, v]) => `${k} ${Array.isArray(v) ? `(${v.length})` : JSON.stringify(v)}`)
    .join(", ");
}

function toIn(r: RuleOut): RuleIn {
  return { doc_type: r.doc_type, name: r.name, check: r.check, params: r.params, blocking: r.blocking, enabled: r.enabled, description: r.description };
}

function TestResult({ name, result }: { name: string; result: RuleTestResult }) {
  return (
    <Panel title={`Test run: ${name} on the last ${result.documents_tested} documents`} right={<span className="sub">dry run, nothing changes</span>}>
      <div className="body">
        <dl className="kv">
          <dt>Would fail</dt>
          <dd className="fig">
            {result.would_fail} document{result.would_fail === 1 ? "" : "s"}
          </dd>
          <dt>Would send to review</dt>
          <dd className="fig">
            {result.newly_to_review} more than today (review rate {formatPercent(result.review_rate_before)} to {formatPercent(result.review_rate_after)})
          </dd>
          <dt>Examples</dt>
          <dd>
            {result.examples.length
              ? result.examples.map((x, i) => (
                  <span key={x.document_id}>
                    {i ? ", " : ""}
                    <Link to={`/app/documents/${x.document_id}`} title={x.message}>
                      {x.filename}
                    </Link>
                  </span>
                ))
              : "none"}
          </dd>
        </dl>
      </div>
    </Panel>
  );
}

function RuleDialog({
  docType,
  rule,
  onClose,
  onTested,
}: {
  docType: string;
  rule: RuleOut | null;
  onClose: () => void;
  onTested: (name: string, r: RuleTestResult) => void;
}) {
  const catalog = useRuleCatalog();
  const save = useSaveRule();
  const test = useTestRule();
  const notify = useToast();
  const choices = (catalog.data ?? []).filter((c) => c.doc_types.includes("*") || c.doc_types.includes(docType));
  const [body, setBody] = useState<RuleIn>(() =>
    rule ? toIn(rule) : { doc_type: docType, name: "", check: "", params: {}, blocking: true, enabled: true, description: "" },
  );
  const info = (catalog.data ?? []).find((c) => c.check === body.check);
  const err = save.error ?? test.error;
  const errText = err instanceof ApiError && err.fieldErrors.length ? err.fieldErrors.join("; ") : err ? errorMessage(err) : null;

  return (
    <Dialog
      open
      onClose={onClose}
      title={rule ? `Edit ${rule.name}` : "Add rule"}
      footer={
        <>
          <Button
            busy={test.isPending}
            disabled={!body.check || body.name.length < 2}
            onClick={() => test.mutate({ rule: body, limit: 200 }, { onSuccess: (r) => onTested(body.name, r) })}
          >
            Test on last 200 documents
          </Button>
          <Button
            variant="ink"
            busy={save.isPending}
            disabled={!body.check || body.name.length < 2}
            onClick={() =>
              save.mutate(
                { id: rule?.id, body },
                {
                  onSuccess: () => {
                    notify(rule ? "Rule saved." : "Rule added.", "good");
                    onClose();
                  },
                },
              )
            }
          >
            {rule ? "Save rule" : "Add rule"}
          </Button>
        </>
      }
    >
      <Field label="Check" hint={info?.description}>
        <select
          value={body.check}
          disabled={!!rule}
          onChange={(e) => {
            const c = choices.find((x) => x.check === e.target.value);
            setBody({ ...body, check: e.target.value, params: c ? defaultParams(c.params_schema) : {}, name: body.name || (c ? c.check.replace(/[^a-z0-9_.]/g, "_") : "") });
          }}
        >
          <option value="">Pick a check</option>
          {choices.map((c) => (
            <option key={c.check} value={c.check}>
              {c.title} ({humanize(c.kind)})
            </option>
          ))}
        </select>
      </Field>
      <Field label="Rule name" hint="lower case, digits, _ and . e.g. total.limit">
        <input value={body.name} readOnly={!!rule} pattern="[a-z0-9_.]+" onChange={(e) => setBody({ ...body, name: e.target.value })} />
      </Field>
      <Field label="What it checks, in words">
        <input value={body.description ?? ""} onChange={(e) => setBody({ ...body, description: e.target.value })} />
      </Field>
      {info ? <ParamsForm schema={info.params_schema} value={body.params ?? {}} onChange={(params) => setBody({ ...body, params })} /> : null}
      <label style={{ display: "flex", gap: "var(--space-xs)", alignItems: "center", fontSize: "var(--text-sm)" }}>
        <input type="checkbox" checked={body.blocking ?? true} onChange={(e) => setBody({ ...body, blocking: e.target.checked })} />
        Blocking: a failure sends the document to review
      </label>
      <label style={{ display: "flex", gap: "var(--space-xs)", alignItems: "center", fontSize: "var(--text-sm)" }}>
        <input type="checkbox" checked={body.enabled ?? true} onChange={(e) => setBody({ ...body, enabled: e.target.checked })} />
        On
      </label>
      {errText ? (
        <p className="error-text" role="alert">
          {errText}
        </p>
      ) : null}
    </Dialog>
  );
}

export default function Rules() {
  useTitle("Verification rules");
  const { can } = useCurrent();
  const notify = useToast();
  const schemas = useSchemas();
  const types = [...Array.from(new Set((schemas.data ?? []).map((s) => s.doc_type))), "case"];
  const [picked, setPicked] = useState<string | null>(null);
  const docType = picked ?? types[0] ?? "case";
  const rules = useRules(docType);
  const save = useSaveRule();
  const del = useDeleteRule();
  const test = useTestRule();
  const [editing, setEditing] = useState<RuleOut | null | "new">(null);
  const [tested, setTested] = useState<{ name: string; result: RuleTestResult } | null>(null);
  const admin = can("admin");
  const titleOf = (t: string) => (t === "case" ? "Cross-document (cases)" : (schemas.data?.find((s) => s.doc_type === t)?.title ?? humanize(t, true)));

  return (
    <>
      <PageHead
        title="Verification rules"
        sub="Checks run in plain code after extraction. A blocking rule that fails sends the document to review."
        right={
          admin ? (
            <Button variant="ink" onClick={() => setEditing("new")}>
              Add rule
            </Button>
          ) : null
        }
      />
      {!admin ? <p className="note">Your role can read rules; changing them needs an admin.</p> : null}
      <Tabs
        label="Document type"
        value={docType}
        onChange={(t) => {
          setPicked(t);
          setTested(null);
        }}
        items={types.map((t) => ({ key: t, label: titleOf(t) }))}
      />
      <section className="panel">
        {rules.isPending ? (
          <LoadingRows />
        ) : rules.isError ? (
          <ErrorState title="Could not load rules" error={rules.error} onRetry={() => void rules.refetch()} />
        ) : rules.data.length === 0 ? (
          <EmptyState title="No rules for this type" action={admin ? <Button onClick={() => setEditing("new")}>Add rule</Button> : undefined} />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Rule</th>
                <th>Kind</th>
                <th>What it checks</th>
                <th>Blocking</th>
                <th>On</th>
                {admin ? (
                  <th>
                    <span className="visually-hidden">Actions</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {rules.data.map((r) => (
                <tr key={r.id}>
                  <td className="fig">{r.name}</td>
                  <td>{humanize(r.kind)}</td>
                  <td>
                    {r.description || r.check}
                    {Object.keys(r.params).length ? <span className="sub">{paramsText(r.params)}</span> : null}
                  </td>
                  <td>{r.blocking ? "yes" : "no"}</td>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`${r.name} on`}
                      checked={r.enabled}
                      disabled={!admin || save.isPending}
                      onChange={(e) =>
                        save.mutate({ id: r.id, body: { ...toIn(r), enabled: e.target.checked } }, { onError: (err) => notify(errorMessage(err), "bad") })
                      }
                    />
                  </td>
                  {admin ? (
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button type="button" className="linklike" onClick={() => setEditing(r)}>
                        Edit
                      </button>{" "}
                      ·{" "}
                      <button
                        type="button"
                        className="linklike"
                        disabled={test.isPending}
                        onClick={() =>
                          test.mutate(
                            { rule: { ...toIn(r), enabled: true }, limit: 200 },
                            { onSuccess: (result) => setTested({ name: r.name, result }), onError: (err) => notify(errorMessage(err), "bad") },
                          )
                        }
                      >
                        Test
                      </button>{" "}
                      ·{" "}
                      <button
                        type="button"
                        className="linklike"
                        onClick={() => {
                          if (window.confirm(`Delete the rule ${r.name}? Documents already checked keep their results.`))
                            del.mutate(r.id, { onError: (err) => notify(errorMessage(err), "bad") });
                        }}
                      >
                        Delete
                      </button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {tested ? <TestResult name={tested.name} result={tested.result} /> : null}
      {editing ? (
        <RuleDialog
          docType={docType}
          rule={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onTested={(name, result) => setTested({ name, result })}
        />
      ) : null}
    </>
  );
}

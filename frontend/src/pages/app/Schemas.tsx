/**
 * Schemas: what to pull out of each document type.
 *   GET /v1/schemas               the tabs (one per type, with its version)
 *   GET /v1/schemas/{type}?version  the definition + its JSON Schema as the server builds it
 *   PUT /v1/schemas/{type}        "Save as vN": a new version; documents read before keep their version
 *   POST /v1/schemas              a new document type (version 1)
 */
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { ApiError, errorMessage } from "../../api/client";
import { useCreateSchema, useSaveSchema, useSchema, useSchemas } from "../../api/hooks/schemas";
import type { DocSchema, FieldSpec } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Dialog } from "../../components/Dialog";
import { Tabs } from "../../components/Tabs";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, Field, LoadingRows, PageHead, Panel } from "../../components/ui";
import { FIELD_TYPES, blankField, localProblems, moveField, removeField, splitList, updateField } from "../../lib/schemaDraft";
import { useTitle } from "../../lib/useTitle";

/**
 * A comma-separated list in one input. It keeps the raw text while typing ("total, " must not lose its comma)
 * and only re-syncs from the prop when the list really changed (another version loaded, rows reordered).
 */
function ListInput({
  value,
  onChange,
  readOnly,
  label,
  placeholder,
  id,
  "aria-describedby": describedBy,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  readOnly: boolean;
  label?: string;
  placeholder?: string;
  id?: string;
  "aria-describedby"?: string;
}) {
  const [text, setText] = useState(value.join(", "));
  const joined = value.join("\u0000");
  useEffect(() => {
    setText((t) => (splitList(t).join("\u0000") === joined ? t : joined.split("\u0000").filter(Boolean).join(", ")));
  }, [joined]);
  return (
    <input
      id={id}
      className={label ? "cell-input" : undefined}
      aria-label={label}
      aria-describedby={describedBy}
      placeholder={placeholder}
      value={text}
      readOnly={readOnly}
      onChange={(e) => {
        setText(e.target.value);
        onChange(splitList(e.target.value));
      }}
    />
  );
}

function FieldRows({
  fields,
  onChange,
  readOnly,
  nested = false,
}: {
  fields: FieldSpec[];
  onChange: (next: FieldSpec[]) => void;
  readOnly: boolean;
  nested?: boolean;
}) {
  const [openTable, setOpenTable] = useState<string | null>(null);
  return (
    <table className="table schema-table">
      <thead>
        <tr>
          <th>Name</th>
          <th>Type</th>
          <th>Required</th>
          <th>Description, told to the model</th>
          <th>Label hints, for rules</th>
          <th>Options</th>
          {readOnly ? null : (
            <th>
              <span className="visually-hidden">Order and remove</span>
            </th>
          )}
        </tr>
      </thead>
      <tbody>
        {fields.map((f, i) => {
          const set = (patch: Partial<FieldSpec>) => onChange(updateField(fields, i, patch));
          const label = f.name || `field ${i + 1}`;
          return [
            <tr key={`${i}-row`}>
              <td className="fig">
                <input className="cell-input fig" aria-label={`Name of ${label}`} value={f.name} readOnly={readOnly} onChange={(e) => set({ name: e.target.value })} />
              </td>
              <td>
                <select
                  className="cell-input"
                  aria-label={`Type of ${label}`}
                  value={f.type}
                  disabled={readOnly}
                  onChange={(e) => set({ type: e.target.value as FieldSpec["type"] })}
                >
                  {FIELD_TYPES.filter((t) => !(nested && t === "table")).map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </td>
              <td>
                <input type="checkbox" aria-label={`${label} required`} checked={f.required} disabled={readOnly} onChange={(e) => set({ required: e.target.checked })} />
              </td>
              <td>
                <input className="cell-input" aria-label={`Description of ${label}`} value={f.description} readOnly={readOnly} onChange={(e) => set({ description: e.target.value })} />
              </td>
              <td>
                <ListInput label={`Label hints for ${label}, comma separated`} value={f.labels} readOnly={readOnly} onChange={(labels) => set({ labels })} />
              </td>
              <td>
                {f.type === "enum" ? (
                  <ListInput
                    label={`Allowed values of ${label}, comma separated`}
                    placeholder="values, comma separated"
                    value={f.enum_values}
                    readOnly={readOnly}
                    onChange={(enum_values) => set({ enum_values })}
                  />
                ) : f.type === "table" ? (
                  <button type="button" className="linklike" aria-expanded={openTable === f.name} onClick={() => setOpenTable(openTable === f.name ? null : f.name)}>
                    {f.columns.length} column{f.columns.length === 1 ? "" : "s"}
                  </button>
                ) : f.type === "text" && !nested ? (
                  <label style={{ display: "inline-flex", gap: "var(--space-2xs)", alignItems: "center", fontSize: "var(--text-xs)" }}>
                    <input type="checkbox" checked={f.letterhead} disabled={readOnly} onChange={(e) => set({ letterhead: e.target.checked })} />
                    letterhead
                  </label>
                ) : null}
              </td>
              {readOnly ? null : (
                <td style={{ whiteSpace: "nowrap" }}>
                  <button type="button" className="icon-btn" aria-label={`Move ${label} up`} disabled={i === 0} onClick={() => onChange(moveField(fields, i, -1))}>
                    ↑
                  </button>
                  <button type="button" className="icon-btn" aria-label={`Move ${label} down`} disabled={i === fields.length - 1} onClick={() => onChange(moveField(fields, i, 1))}>
                    ↓
                  </button>
                  <button type="button" className="icon-btn" aria-label={`Remove ${label}`} onClick={() => onChange(removeField(fields, i))}>
                    ✕
                  </button>
                </td>
              )}
            </tr>,
            f.type === "table" && openTable === f.name ? (
              <tr key={`${i}-cols`}>
                <td colSpan={readOnly ? 6 : 7} style={{ background: "var(--color-paper)" }}>
                  <p className="sub" style={{ marginBottom: "var(--space-xs)" }}>
                    Columns of {f.name}
                  </p>
                  <FieldRows fields={f.columns} readOnly={readOnly} nested onChange={(cols) => set({ columns: cols })} />
                  {readOnly ? null : (
                    <Button onClick={() => set({ columns: [...f.columns, blankField(f.columns)] })}>Add column</Button>
                  )}
                </td>
              </tr>
            ) : null,
          ];
        })}
      </tbody>
    </table>
  );
}

function NewTypeDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateSchema();
  const nav = useNavigate();
  const [docType, setDocType] = useState("");
  const [title, setTitle] = useState("");
  const [first, setFirst] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    // The server refuses a schema with no fields, so a new type starts with the one value it is for.
    const field: FieldSpec = { ...blankField([]), name: first.trim(), required: true };
    const definition: DocSchema = { doc_type: docType.trim(), title: title.trim(), version: 1, description: "", keywords: [], fields: [field] };
    const out = await create.mutateAsync({ definition });
    onClose();
    nav(`/app/schemas/${out.doc_type}`);
  }

  const err = create.error instanceof ApiError && create.error.fieldErrors.length ? create.error.fieldErrors.join("; ") : create.isError ? errorMessage(create.error) : null;
  return (
    <Dialog open={open} onClose={onClose} title="New document type">
      <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
        <Field label="Type name" hint="lower case and _, e.g. purchase_order. Documents are classified into it.">
          <input value={docType} pattern="[a-z][a-z0-9_]*" required onChange={(e) => setDocType(e.target.value)} />
        </Field>
        <Field label="Title">
          <input value={title} required onChange={(e) => setTitle(e.target.value)} placeholder="Purchase order" />
        </Field>
        <Field label="First field" hint="The main value to pull out, e.g. po_number. Add the rest in the editor." error={err}>
          <input value={first} pattern="[a-z][a-z0-9_]*" required onChange={(e) => setFirst(e.target.value)} />
        </Field>
        <div style={{ display: "flex", gap: "var(--space-sm)", justifyContent: "flex-end" }}>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="ink" type="submit" busy={create.isPending}>
            Create version 1
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Editor({ docType, readOnly }: { docType: string; readOnly: boolean }) {
  const notify = useToast();
  const [params, setParams] = useSearchParams();
  const version = params.get("version") ? Number(params.get("version")) : undefined;
  const schema = useSchema(docType, version);
  const save = useSaveSchema(docType);
  const [draft, setDraft] = useState<DocSchema | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  useEffect(() => {
    if (schema.data) {
      setDraft(structuredClone(schema.data.definition));
      setProblems([]);
    }
  }, [schema.data]);

  const latest = schema.data ? Math.max(...schema.data.versions, schema.data.version) : 0;
  const viewingOld = !!schema.data && schema.data.version !== latest;
  const locked = readOnly || viewingOld;
  const dirty = useMemo(() => !!draft && !!schema.data && JSON.stringify(draft) !== JSON.stringify(schema.data.definition), [draft, schema.data]);

  if (schema.isPending || !draft)
    return schema.isError ? (
      <section className="panel">
        <ErrorState error={schema.error} onRetry={() => void schema.refetch()} />
      </section>
    ) : (
      <section className="panel">
        <LoadingRows rows={6} />
      </section>
    );
  const s = schema.data!;

  function doSave() {
    if (!draft) return;
    const local = localProblems(draft.fields);
    if (local.length) {
      setProblems(local);
      return;
    }
    save.mutate(
      { definition: draft },
      {
        onSuccess: (out) => {
          setProblems([]);
          setParams({}, { replace: true });
          notify(`Saved as v${out.version}.`, "good");
        },
        onError: (err) => setProblems(err instanceof ApiError && err.fieldErrors.length ? err.fieldErrors : [errorMessage(err)]),
      },
    );
  }

  return (
    <>
      <div className="filters">
        <label className="visually-hidden" htmlFor="sv">
          Version
        </label>
        <select
          id="sv"
          className="chip"
          value={s.version}
          onChange={(e) => setParams(Number(e.target.value) === latest ? {} : { version: e.target.value }, { replace: true })}
        >
          {[...s.versions].sort((a, b) => b - a).map((v) => (
            <option key={v} value={v}>
              Version {v}
              {v === latest ? " (current)" : ""}
            </option>
          ))}
        </select>
        {viewingOld ? <span className="sub">An older version, read only. Documents read with it keep it.</span> : null}
        <span style={{ flex: 1 }} />
        {locked ? null : (
          <Button variant="ink" busy={save.isPending} disabled={!dirty} onClick={doSave}>
            Save as v{latest + 1}
          </Button>
        )}
      </div>
      {problems.length ? (
        <div className="reason" role="alert">
          <strong>Not saved.</strong>
          <ul className="errors">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div style={{ display: "grid", gap: "var(--space-lg)" }}>
        <div className="grid-main">
          <Panel title="About this type">
            <div className="body form">
              <Field label="Title">
                <input value={draft.title} readOnly={locked} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
              </Field>
              <Field label="Keywords, for the free classifier" hint="comma separated">
                <ListInput value={draft.keywords} readOnly={locked} onChange={(keywords) => setDraft({ ...draft, keywords })} />
              </Field>
              <Field label="Description, told to the model">
                <input value={draft.description} readOnly={locked} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
              </Field>
            </div>
          </Panel>
          <Panel title="As JSON Schema" right={<span className="sub">{dirty ? `from v${s.version}; save to update` : `v${s.version}, built by the server`}</span>}>
            <pre className="editor" style={{ maxHeight: 320, overflow: "auto" }}>
              {JSON.stringify(s.json_schema, null, 2)}
            </pre>
          </Panel>
        </div>
        <Panel
            title="Fields"
            right={
              locked ? (
                <span className="sub">{draft.fields.length} fields</span>
              ) : (
                <Button onClick={() => setDraft({ ...draft, fields: [...draft.fields, blankField(draft.fields)] })}>Add field</Button>
              )
            }
          >
            {draft.fields.length ? (
              <FieldRows fields={draft.fields} readOnly={locked} onChange={(fields) => setDraft({ ...draft, fields })} />
            ) : (
              <EmptyState title="No fields yet">{locked ? "This version has no fields." : "Add the first value to pull out of this document type."}</EmptyState>
            )}
          </Panel>
      </div>
    </>
  );
}

export default function Schemas() {
  useTitle("Schemas");
  const { docType } = useParams();
  const nav = useNavigate();
  const { can } = useCurrent();
  const list = useSchemas();
  const [newOpen, setNewOpen] = useState(false);
  const admin = can("admin");

  if (!docType && list.data?.[0]) return <Navigate to={`/app/schemas/${list.data[0].doc_type}`} replace />;

  return (
    <>
      <PageHead
        title="Schemas"
        sub="What to pull out of each document type. Changes make a new version; old results keep theirs."
        right={admin ? <Button onClick={() => setNewOpen(true)}>New document type</Button> : null}
      />
      {!admin ? <p className="note">Your role can read schemas; editing needs an admin.</p> : null}
      {list.isPending ? (
        <section className="panel">
          <LoadingRows />
        </section>
      ) : list.isError ? (
        <section className="panel">
          <ErrorState title="Could not load schemas" error={list.error} onRetry={() => void list.refetch()} />
        </section>
      ) : list.data.length === 0 ? (
        <section className="panel">
          <EmptyState title="No document types yet" action={admin ? <Button onClick={() => setNewOpen(true)}>New document type</Button> : undefined}>
            Make one, or start an organisation from the invoice template.
          </EmptyState>
        </section>
      ) : (
        <>
          <Tabs
            label="Document types"
            value={docType ?? ""}
            onChange={(k) => nav(`/app/schemas/${k}`)}
            items={list.data.map((s) => ({ key: s.doc_type, label: `${s.title} v${s.version}${s.is_template && !s.is_active ? " (template)" : ""}` }))}
          />
          {docType ? <Editor key={docType} docType={docType} readOnly={!admin} /> : null}
        </>
      )}
      <NewTypeDialog open={newOpen} onClose={() => setNewOpen(false)} />
    </>
  );
}

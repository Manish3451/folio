/**
 * Form controls drawn from a JSON Schema (a rule check's params_schema), so a new check on the server shows
 * up in the rules editor without frontend changes. Handles the shapes checks use: number, integer, string,
 * boolean, enum, and arrays of strings (one per line).
 */
import { useId } from "react";

interface Prop {
  type?: string | string[];
  title?: string;
  description?: string;
  enum?: unknown[];
  items?: { type?: string };
  default?: unknown;
  minimum?: number;
  maximum?: number;
}

function typeOf(p: Prop): string {
  const t = Array.isArray(p.type) ? p.type.find((x) => x !== "null") : p.type;
  if (p.enum) return "enum";
  return t ?? "string";
}

/** Defaults from the schema, for a new rule. */
export function defaultParams(schema: Record<string, unknown>): Record<string, unknown> {
  const props = (schema.properties ?? {}) as Record<string, Prop>;
  return Object.fromEntries(Object.entries(props).filter(([, p]) => p.default !== undefined).map(([k, p]) => [k, p.default]));
}

export function ParamsForm({
  schema,
  value,
  onChange,
  disabled,
}: {
  schema: Record<string, unknown>;
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
  disabled?: boolean;
}) {
  const base = useId();
  const props = (schema.properties ?? {}) as Record<string, Prop>;
  const required = new Set((schema.required as string[] | undefined) ?? []);
  const entries = Object.entries(props);
  if (!entries.length) return <p className="sub">This check takes no settings.</p>;

  return (
    <>
      {entries.map(([key, p]) => {
        const id = `${base}-${key}`;
        const t = typeOf(p);
        const label = `${p.title ?? key}${required.has(key) ? "" : " (optional)"}`;
        const v = value[key];
        const set = (x: unknown) => onChange({ ...value, [key]: x });
        let control;
        if (t === "boolean")
          return (
            <label key={key} style={{ display: "flex", gap: "var(--space-xs)", alignItems: "center", fontSize: "var(--text-sm)" }}>
              <input type="checkbox" checked={!!v} disabled={disabled} onChange={(e) => set(e.target.checked)} />
              {label}
              {p.description ? <span className="sub">{p.description}</span> : null}
            </label>
          );
        if (t === "enum")
          control = (
            <select id={id} value={String(v ?? "")} disabled={disabled} onChange={(e) => set(e.target.value)}>
              <option value="">–</option>
              {p.enum!.map((o) => (
                <option key={String(o)} value={String(o)}>
                  {String(o)}
                </option>
              ))}
            </select>
          );
        else if (t === "number" || t === "integer")
          control = (
            <input
              id={id}
              type="number"
              step={t === "integer" ? 1 : "any"}
              min={p.minimum}
              max={p.maximum}
              value={v === undefined || v === null ? "" : String(v)}
              disabled={disabled}
              onChange={(e) => set(e.target.value === "" ? undefined : Number(e.target.value))}
            />
          );
        else if (t === "array")
          control = (
            <textarea
              id={id}
              value={Array.isArray(v) ? v.join("\n") : ""}
              disabled={disabled}
              placeholder="one per line"
              onChange={(e) => set(e.target.value.split("\n").map((s) => s.trim()).filter(Boolean))}
            />
          );
        else control = <input id={id} value={String(v ?? "")} disabled={disabled} onChange={(e) => set(e.target.value)} />;
        return (
          <div className="field" key={key}>
            <label htmlFor={id}>{label}</label>
            {control}
            {p.description ? <span className="hint">{p.description}</span> : null}
          </div>
        );
      })}
    </>
  );
}

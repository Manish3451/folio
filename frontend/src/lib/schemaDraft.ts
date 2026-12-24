/**
 * Pure helpers for the schema editor, so the table UI stays simple and the edits are easy to test.
 * A draft is a DocSchema being edited; every helper returns a NEW array (React state is never mutated).
 */
import type { FieldSpec, FieldType } from "../api/types";

export const FIELD_TYPES: FieldType[] = ["text", "money", "number", "integer", "date", "boolean", "enum", "table"];

export function blankField(existing: FieldSpec[]): FieldSpec {
  let n = existing.length + 1;
  while (existing.some((f) => f.name === `field_${n}`)) n++;
  return { name: `field_${n}`, type: "text", required: false, description: "", labels: [], enum_values: [], columns: [], letterhead: false };
}

export function moveField(fields: FieldSpec[], index: number, delta: -1 | 1): FieldSpec[] {
  const to = index + delta;
  if (to < 0 || to >= fields.length) return fields;
  const next = [...fields];
  const [item] = next.splice(index, 1);
  if (item) next.splice(to, 0, item);
  return next;
}

export function updateField(fields: FieldSpec[], index: number, patch: Partial<FieldSpec>): FieldSpec[] {
  return fields.map((f, i) => (i === index ? { ...f, ...patch } : f));
}

export function removeField(fields: FieldSpec[], index: number): FieldSpec[] {
  return fields.filter((_, i) => i !== index);
}

/** "total, amount due" <-> ["total", "amount due"] */
export function splitList(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Problems the server would also reject, shown before saving: empty or repeated names, bad snake_case. */
export function localProblems(fields: FieldSpec[], where = ""): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  fields.forEach((f, i) => {
    const at = `${where}${f.name || `field ${i + 1}`}`;
    if (!f.name) out.push(`${where}field ${i + 1}: needs a name`);
    else if (!/^[a-z][a-z0-9_]*$/.test(f.name)) out.push(`${at}: use lower case letters, digits and _ only`);
    if (f.name && seen.has(f.name)) out.push(`${at}: the name is used twice`);
    seen.add(f.name);
    if (f.type === "enum" && f.enum_values.length === 0) out.push(`${at}: an enum needs at least one value`);
    if (f.type === "table") {
      if (f.columns.length === 0) out.push(`${at}: a table needs at least one column`);
      out.push(...localProblems(f.columns, `${f.name}.`));
    }
  });
  return out;
}

/**
 * Review corrections: which fields a reviewer may fix, what to pre-fill, and how typed text becomes a value.
 *
 *   failed check "arithmetic.total" (fields subtotal, tax, total; expected 2592.0)
 *     ─▶ inputs for subtotal, tax, total; total pre-filled with 2592.0 (the check's own result)
 */
import type { CheckOut, FieldOut } from "../api/types";
import { formatValue } from "./format";

export interface CorrectionRow {
  path: string;
  field: FieldOut | null;
  /** what the document says now */
  current: string;
  /** what the input starts with: the check's expected value when it has one, else the current value */
  initial: string;
  expected: string | null;
  message: string;
}

/**
 * One row per field a failed check names. A check's `expected` belongs to the value it computed, which is
 * the LAST path it lists ("a + b = c": c), or the only one.
 */
export function correctionRows(failed: CheckOut[], fields: FieldOut[]): CorrectionRow[] {
  const rows = new Map<string, CorrectionRow>();
  for (const check of failed) {
    check.field_paths.forEach((path, i) => {
      const field = fields.find((f) => f.path === path) ?? null;
      const current = formatValue(field?.value);
      const isTarget = i === check.field_paths.length - 1 && check.expected !== null && check.expected !== undefined;
      const expected = isTarget ? formatValue(check.expected) : null;
      const prev = rows.get(path);
      if (prev && (prev.expected !== null || expected === null)) return;
      rows.set(path, { path, field, current, initial: expected ?? current, expected, message: check.message });
    });
  }
  return [...rows.values()];
}

/** Text from an input back into a JSON value of the same kind as the original. Empty means "no value". */
export function parseCorrection(text: string, original: unknown): unknown {
  const t = text.trim();
  if (t === "") return null;
  if (typeof original === "number") {
    const n = Number(t.replace(/,/g, ""));
    return Number.isFinite(n) ? n : t;
  }
  if (typeof original === "boolean") {
    if (/^(true|yes|1)$/i.test(t)) return true;
    if (/^(false|no|0)$/i.test(t)) return false;
  }
  if (original === null || original === undefined) {
    const n = Number(t.replace(/,/g, ""));
    if (/^-?[\d,]+(\.\d+)?$/.test(t) && Number.isFinite(n)) return n;
  }
  return t;
}

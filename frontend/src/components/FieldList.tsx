/**
 * Extracted fields as a list of buttons (the mockup's .fields): value, confidence, page + quote, and a chip
 * per check that mentions the field. Up/Down arrows move between fields; Enter/click selects, which lights
 * the field's box on the page.
 */
import { useRef, type KeyboardEvent } from "react";
import type { CheckOut, FieldOut } from "../api/types";
import { formatScore, formatValue } from "../lib/format";
import { checkTone } from "../lib/status";
import { Tag } from "./ui";

/** The checks that mention this field, by name (FieldOut.checks lists names). */
export function checksFor(field: FieldOut, checks: CheckOut[]): CheckOut[] {
  return field.checks.map((n) => checks.find((c) => c.name === n)).filter((c): c is CheckOut => !!c);
}

export function fieldFails(field: FieldOut, checks: CheckOut[]): boolean {
  return checksFor(field, checks).some((c) => c.status === "fail");
}

export function FieldList({
  fields,
  checks,
  selected,
  onSelect,
}: {
  fields: FieldOut[];
  checks: CheckOut[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKey(e: KeyboardEvent<HTMLButtonElement>, i: number) {
    const next = e.key === "ArrowDown" ? i + 1 : e.key === "ArrowUp" ? i - 1 : -1;
    if (next < 0 || next >= fields.length) return;
    e.preventDefault();
    refs.current[next]?.focus();
    const f = fields[next];
    if (f) onSelect(f.id);
  }

  return (
    <ul className="fields" aria-label="Extracted fields">
      {fields.map((f, i) => {
        const value = formatValue(f.value);
        const fc = checksFor(f, checks);
        return (
          <li key={f.id}>
            <button
              ref={(el) => {
                refs.current[i] = el;
              }}
              type="button"
              aria-pressed={selected === f.id}
              onClick={() => onSelect(f.id)}
              onKeyDown={(e) => onKey(e, i)}
            >
              <span className="name">{f.path}</span>
              <span className="conf" title="confidence">
                {formatScore(f.confidence)}
              </span>
              <span className="val">{value || <span className="empty-val">empty</span>}</span>
              <span className="conf">{f.source === "rules" ? "" : f.source}</span>
              <span className="quote">
                {f.page ? `page ${f.page}` : "no page"}
                {f.quote ? `, quote “${f.quote}”` : ", no quote"}
              </span>
              {fc.length || (f.ocr_confidence !== null && f.ocr_confidence < 0.8) ? (
                <span className="checks">
                  {fc.map((c) => (
                    <Tag key={c.name} tone={checkTone(c.status)} title={c.message}>
                      {c.name}
                    </Tag>
                  ))}
                  {f.ocr_confidence !== null && f.ocr_confidence < 0.8 ? <Tag>OCR line {formatScore(f.ocr_confidence)}</Tag> : null}
                </span>
              ) : null}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

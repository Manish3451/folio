/**
 * Small UI primitives, each a thin wrapper over the mockup's own classes (parts.css / app.css), so the
 * markup stays the same as design/mockups and the look comes from the Coral stylesheet.
 */
import { useId, type ButtonHTMLAttributes, type ReactElement, type ReactNode } from "react";
import { cloneElement, isValidElement } from "react";
import { errorMessage } from "../api/client";
import type { DocumentStatus } from "../api/types";
import { humanize } from "../lib/format";
import { statusTone } from "../lib/status";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "ink" | "card" | "danger";
  small?: boolean;
  busy?: boolean;
};

/** Letterpress button: "ink" = the one main action, "card" = everything else. */
export function Button({ variant = "card", small = true, busy, className = "", children, disabled, ...rest }: ButtonProps) {
  const v = variant === "ink" ? "btn--ink" : variant === "danger" ? "btn--card btn--danger" : "btn--card";
  return (
    <button
      type="button"
      className={`btn ${v}${small ? " sm" : ""} ${className}`.trim()}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? <Spinner label="" /> : null}
      {children}
    </button>
  );
}

export type Tone = "ok" | "fail" | "soft" | "warn" | "ink" | "";

/** An ink-outlined status label. Green = settled good, red = a person must look. */
export function Tag({ tone = "", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={`tag ${tone}`.trim()} title={title}>
      {children}
    </span>
  );
}

export function StatusChip({ status }: { status: DocumentStatus }) {
  return <Tag tone={statusTone(status)}>{humanize(status)}</Tag>;
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <span className="spinner" role={label ? "status" : undefined} aria-label={label || undefined} />
  );
}

/** The page heading block: optional breadcrumbs, title, one-line explanation, actions on the right. */
export function PageHead({ title, sub, right, crumbs }: { title: ReactNode; sub?: ReactNode; right?: ReactNode; crumbs?: ReactNode }) {
  return (
    <div className="head">
      <div>
        {crumbs ? <p className="crumbs">{crumbs}</p> : null}
        <h1>{title}</h1>
        {sub ? <p>{sub}</p> : null}
      </div>
      <span className="grow" />
      {right}
    </div>
  );
}

/** A white panel with an optional header row (title, then anything right-aligned). */
export function Panel({
  title,
  right,
  children,
  className = "",
  id,
  labelledBy,
}: {
  title?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  id?: string;
  labelledBy?: string;
}) {
  const hid = useId();
  return (
    <section className={`panel ${className}`.trim()} id={id} aria-labelledby={title ? hid : labelledBy}>
      {title ? (
        <header>
          <h2 id={hid}>{title}</h2>
          <span className="grow" />
          {right}
        </header>
      ) : null}
      {children}
    </section>
  );
}

export interface Column {
  label: ReactNode;
  num?: boolean;
  hidden?: boolean;
}

/** A plain data table with the mockup's look; rows are passed as children <tr>s. */
export function Table({ columns, children, caption }: { columns?: Column[]; children: ReactNode; caption?: string }) {
  return (
    <table className="table">
      {caption ? <caption className="visually-hidden">{caption}</caption> : null}
      {columns ? (
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={i} className={c.num ? "num" : undefined}>
                {c.hidden ? <span className="visually-hidden">{c.label}</span> : c.label}
              </th>
            ))}
          </tr>
        </thead>
      ) : null}
      <tbody>{children}</tbody>
    </table>
  );
}

/**
 * A labelled form control. Pass exactly one input/select/textarea as the child; it gets the id, and
 * aria-describedby pointing at the hint or the error.
 */
export function Field({
  label,
  hint,
  error,
  children,
  className = "",
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  children: ReactElement<{ id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean }>;
  className?: string;
}) {
  const id = useId();
  const hintId = `${id}-hint`;
  const control = isValidElement(children)
    ? cloneElement(children, {
        id,
        "aria-describedby": hint || error ? hintId : undefined,
        "aria-invalid": error ? true : undefined,
      })
    : children;
  return (
    <div className={`field${error ? " bad" : ""} ${className}`.trim()}>
      <label htmlFor={id}>{label}</label>
      {control}
      {error || hint ? (
        <span className="hint" id={hintId}>
          {error ?? hint}
        </span>
      ) : null}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state">
      <strong>{title}</strong>
      {children ? <span>{children}</span> : null}
      {action}
    </div>
  );
}

export function ErrorState({ title = "Could not load this", error, onRetry }: { title?: string; error: unknown; onRetry?: () => void }) {
  return (
    <div className="state" role="alert">
      <strong>{title}</strong>
      <span>{errorMessage(error)}</span>
      {onRetry ? <Button onClick={onRetry}>Try again</Button> : null}
    </div>
  );
}

/** Shimmering placeholder lines while a list loads. */
export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="body" aria-busy="true" aria-label="Loading" style={{ display: "grid", gap: "var(--space-sm)" }}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={i === rows - 1 ? { width: "60%" } : undefined} />
      ))}
    </div>
  );
}

/** A horizontal share bar (0..1), with its label and figure, as in the mockup's .hbars rows. */
export function HBar({ label, share, figure }: { label: ReactNode; share: number; figure: ReactNode }) {
  const pct = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div>
      <span>{label}</span>
      <span className="bar" role="presentation">
        <i style={{ width: `${pct}%` }} />
      </span>
      <b>{figure}</b>
    </div>
  );
}

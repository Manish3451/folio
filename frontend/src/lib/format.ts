/**
 * Formatting for everything a person reads: money, dates, "4 min ago", percentages, sizes.
 * All functions take an optional `now` / locale-free inputs so tests are deterministic.
 */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 1690.2 -> "$1,690.20"; small per-document costs keep 3 decimals so $0.006 does not read as $0.01. */
export function formatMoney(value: number | null | undefined, opts: { currency?: string; precise?: boolean } = {}): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  const digits = opts.precise ? 3 : 2;
  const sign = value < 0 ? "-" : "";
  const body = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const cur = opts.currency ?? "USD";
  return cur === "USD" ? `${sign}$${body}` : `${sign}${body} ${cur}`;
}

/** 0.814 -> "81.4%". Values are shares (0..1), as the API sends them. */
export function formatPercent(share: number | null | undefined, digits = 1): string {
  if (share === null || share === undefined || Number.isNaN(share)) return "–";
  return `${(share * 100).toFixed(digits)}%`;
}

/** Plain thousands separators: 1284 -> "1,284". */
export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return "–";
  return n.toLocaleString("en-US");
}

/** "2026-12-02" or an ISO datetime -> "02 Dec 2026". Date-only strings are not shifted by time zones. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (dateOnly) {
    const [, y, m, d] = dateOnly;
    return `${d} ${MONTHS[Number(m) - 1]} ${y}`;
  }
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return iso;
  return `${String(t.getDate()).padStart(2, "0")} ${MONTHS[t.getMonth()]} ${t.getFullYear()}`;
}

/** Short axis label for a day: "2026-12-11" -> "11 Dec". */
export function formatDay(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${m[3]} ${MONTHS[Number(m[2]) - 1]}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return iso;
  const hh = String(t.getHours()).padStart(2, "0");
  const mm = String(t.getMinutes()).padStart(2, "0");
  return `${formatDate(iso)}, ${hh}:${mm}`;
}

/** "just now", "4 min ago", "2 h ago", "yesterday", "3 days ago", then the date. */
export function relativeTime(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "–";
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return iso;
  const s = Math.round((now.getTime() - t.getTime()) / 1000);
  if (s < 45) return "just now";
  const min = Math.round(s / 60);
  if (min < 60) return `${min} min ago`;
  const h = Math.round(min / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  if (d === 1) return "yesterday";
  if (d < 7) return `${d} days ago`;
  return formatDate(iso);
}

/** How long something has waited, without "ago": "4 min", "1 h", "3 days". */
export function waitingFor(iso: string, now: Date = new Date()): string {
  const s = Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${min} min`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h} h`;
  return `${Math.round(h / 24)} days`;
}

/** 14.2 -> "14 s", 0.31 -> "0.3 s", 95 -> "1 min 35 s". */
export function formatSeconds(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "–";
  if (sec < 10) return `${sec.toFixed(1)} s`;
  if (sec < 60) return `${Math.round(sec)} s`;
  const m = Math.floor(sec / 60);
  return `${m} min ${Math.round(sec - m * 60)} s`;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** 0.987 -> "0.99" (confidence scores). */
export function formatScore(x: number | null | undefined, digits = 2): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  return x.toFixed(digits);
}

/** Any extracted value as text: null shows as nothing, objects as compact JSON. */
export function formatValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return JSON.stringify(v);
}

/** plural(1, "field") -> "1 field", plural(3, "field") -> "3 fields". */
export function plural(n: number, word: string, many = `${word}s`): string {
  return `${formatCount(n)} ${n === 1 ? word : many}`;
}

/** "needs_review" -> "needs review", "claim_form" -> "Claim form". */
export function humanize(s: string, capital = false): string {
  const t = s.replace(/[_.]/g, " ");
  return capital ? t.charAt(0).toUpperCase() + t.slice(1) : t;
}

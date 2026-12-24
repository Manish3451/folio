/**
 * The one way the app talks to the backend: typed JSON over fetch.
 *
 *   api.get<DocumentPage>("/v1/documents", { status: "done" })
 *     ─▶ fetch("/v1/documents?status=done", headers: auth + org)
 *     ─▶ 2xx: parsed JSON (204: undefined)
 *     ─▶ 4xx/5xx: throws ApiError(status, detail)   ← FastAPI's {"detail": ...}, also its 422 list form
 *     ─▶ no answer at all: throws ApiError(0, "The server did not answer...")
 */
import { authHeaders } from "./session";

export type Query = Record<string, string | number | boolean | null | undefined>;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  /** For 422s: one readable line per invalid field, e.g. "definition.fields.0.name: field required". */
  readonly fieldErrors: string[];

  constructor(status: number, detail: string, fieldErrors: string[] = []) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.fieldErrors = fieldErrors;
  }
}

interface ValidationItem {
  loc?: (string | number)[];
  msg?: string;
}

/** Turn any error body into one sentence plus per-field lines. */
export function parseErrorBody(status: number, body: unknown, statusText = ""): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return new ApiError(status, detail);
  if (Array.isArray(detail)) {
    const lines = (detail as ValidationItem[]).map((d) => {
      const loc = (d.loc ?? []).filter((p) => p !== "body").join(".");
      return loc ? `${loc}: ${d.msg ?? "invalid"}` : (d.msg ?? "invalid");
    });
    return new ApiError(status, lines[0] ?? "The request was not valid.", lines);
  }
  if (typeof body === "string" && body.trim()) return new ApiError(status, body.trim().slice(0, 300));
  return new ApiError(status, statusText || `Request failed with status ${status}.`);
}

export function buildUrl(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

interface RequestOptions {
  query?: Query;
  json?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

async function send(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json", ...authHeaders(), ...opts.headers };
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), { method, headers, body, signal: opts.signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "The server did not answer. Check your connection and try again.");
  }
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let parsed: unknown = text;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      // not JSON (a proxy error page, for example): keep the text
    }
    throw parseErrorBody(res.status, parsed, res.statusText);
  }
  return res;
}

async function json<T>(method: string, path: string, opts?: RequestOptions): Promise<T> {
  const res = await send(method, path, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => json<T>("GET", path, { query, signal }),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    json<T>("POST", path, { json: body ?? {}, headers }),
  put: <T>(path: string, body: unknown) => json<T>("PUT", path, { json: body }),
  patch: <T>(path: string, body: unknown) => json<T>("PATCH", path, { json: body }),
  del: (path: string) => json<void>("DELETE", path),
  upload: <T>(path: string, form: FormData, headers?: Record<string, string>) =>
    json<T>("POST", path, { form, headers }),
  /** A file download that needs the auth headers (so a plain <a href> would not work). */
  blob: async (path: string): Promise<{ blob: Blob; filename: string | null }> => {
    const res = await send("GET", path);
    const cd = res.headers.get("Content-Disposition") ?? "";
    const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
    return { blob: await res.blob(), filename: m?.[1] ? decodeURIComponent(m[1]) : null };
  },
};

/** One sentence for any error a hook can throw. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}

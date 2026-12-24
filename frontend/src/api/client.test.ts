import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, buildUrl, errorMessage, parseErrorBody } from "./client";
import { setCredentials, setOrgId } from "./session";

function mockFetch(status: number, body: string, headers: Record<string, string> = {}) {
  const fn = vi.fn(async (_url: string, _init?: RequestInit) => new Response(status === 204 ? null : body, { status, headers }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setCredentials(null);
  setOrgId(null);
});

describe("parseErrorBody", () => {
  it("keeps FastAPI's string detail", () => {
    const e = parseErrorBody(409, { detail: "same Idempotency-Key, different file" });
    expect(e.status).toBe(409);
    expect(e.detail).toBe("same Idempotency-Key, different file");
  });

  it("turns a 422 list into one line per field, without the 'body' prefix", () => {
    const e = parseErrorBody(422, {
      detail: [
        { loc: ["body", "definition", "fields", 0, "name"], msg: "field required" },
        { loc: ["body", "title"], msg: "too short" },
      ],
    });
    expect(e.detail).toBe("definition.fields.0.name: field required");
    expect(e.fieldErrors).toEqual(["definition.fields.0.name: field required", "title: too short"]);
  });

  it("falls back to text, then to the status", () => {
    expect(parseErrorBody(502, "Bad gateway from proxy").detail).toBe("Bad gateway from proxy");
    expect(parseErrorBody(500, null, "").detail).toBe("Request failed with status 500.");
  });
});

describe("api client", () => {
  it("sends auth and org headers, and parses JSON", async () => {
    const f = mockFetch(200, JSON.stringify({ ok: true }));
    setCredentials({ kind: "dev", email: "asha@example.com" });
    setOrgId("org-1");
    const out = await api.get<{ ok: boolean }>("/v1/me");
    expect(out.ok).toBe(true);
    const init = f.mock.calls[0]![1]!;
    const h = init.headers as Record<string, string>;
    expect(h["X-Dev-User"]).toBe("asha@example.com");
    expect(h["X-Org-Id"]).toBe("org-1");
    expect(h.Authorization).toBeUndefined();
  });

  it("uses a bearer token in Supabase mode", async () => {
    const f = mockFetch(200, "{}");
    setCredentials({ kind: "bearer", token: "jwt-123" });
    await api.post("/v1/orgs", { name: "Acme" });
    const init = f.mock.calls[0]![1]!;
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer jwt-123");
    expect(init.body).toBe(JSON.stringify({ name: "Acme" }));
  });

  it("throws a typed ApiError with the server's detail", async () => {
    mockFetch(403, JSON.stringify({ detail: "admins only" }), { "Content-Type": "application/json" });
    const err = await api.get("/v1/api-keys").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(403);
    expect(errorMessage(err)).toBe("admins only");
  });

  it("returns undefined for 204", async () => {
    mockFetch(204, "");
    await expect(api.del("/v1/rules/1")).resolves.toBeUndefined();
  });

  it("reports a dropped connection as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const err = (await api.get("/v1/health").catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(0);
    expect(err.detail).toMatch(/did not answer/);
  });

  it("builds query strings without empty values", () => {
    expect(buildUrl("/v1/documents", { status: "done", q: "", type: undefined, days: 7, cursor: null })).toBe("/v1/documents?status=done&days=7");
    expect(buildUrl("/v1/documents", {})).toBe("/v1/documents");
  });
});

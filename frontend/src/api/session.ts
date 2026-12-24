/**
 * Who is calling and for which organisation. The auth layer writes here; the fetch client reads it on
 * every request, so pages never pass tokens around.
 *
 *   AuthProvider ──setCredentials()──▶ session ◀──read── client.request() ──▶ headers
 *   org switcher ──setOrgId()────────▶ session            Authorization / X-Dev-User / X-Org-Id
 */

export type Credentials = { kind: "bearer"; token: string } | { kind: "dev"; email: string } | null;

const ORG_KEY = "folio.org";

let credentials: Credentials = null;
let orgId: string | null = readStoredOrg();

function readStoredOrg(): string | null {
  try {
    return globalThis.localStorage?.getItem(ORG_KEY) ?? null;
  } catch {
    return null;
  }
}

export function setCredentials(next: Credentials): void {
  credentials = next;
}

export function getCredentials(): Credentials {
  return credentials;
}

/** The org every request runs in (X-Org-Id). Remembered across reloads. */
export function setOrgId(next: string | null): void {
  orgId = next;
  try {
    if (next) localStorage.setItem(ORG_KEY, next);
    else localStorage.removeItem(ORG_KEY);
  } catch {
    // storage can be blocked (private mode); the in-memory value still works for this tab
  }
}

export function getOrgId(): string | null {
  return orgId;
}

/** Headers that identify the caller, added to every /v1 request. */
export function authHeaders(): Record<string, string> {
  const h: Record<string, string> = {};
  if (credentials?.kind === "bearer") h.Authorization = `Bearer ${credentials.token}`;
  if (credentials?.kind === "dev") h["X-Dev-User"] = credentials.email;
  if (orgId) h["X-Org-Id"] = orgId;
  return h;
}

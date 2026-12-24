/**
 * API keys (GET/POST/DELETE /v1/api-keys) and webhooks (GET/POST/PATCH/DELETE /v1/webhooks, deliveries,
 * test delivery). Keys and webhook secrets are shown once, at creation, then never again.
 */
import { useState, type FormEvent } from "react";
import { ApiError, errorMessage } from "../../api/client";
import {
  useApiKeys,
  useCreateApiKey,
  useCreateWebhook,
  useDeleteWebhook,
  useDeliveries,
  useRevokeApiKey,
  useTestWebhook,
  useUpdateWebhook,
  useWebhooks,
} from "../../api/hooks/integrations";
import type { ApiKeyCreated, WebhookCreated, WebhookEvent, WebhookOut } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Dialog } from "../../components/Dialog";
import { Secret } from "../../components/Secret";
import { useToast } from "../../components/toast-context";
import { Button, EmptyState, ErrorState, Field, LoadingRows, PageHead, Panel, Tag } from "../../components/ui";
import { relativeTime } from "../../lib/format";
import { useTitle } from "../../lib/useTitle";

const EVENTS: WebhookEvent[] = ["document.done", "document.needs_review", "document.failed", "case.updated"];

function NewKeyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateApiKey();
  const [name, setName] = useState("");
  const [role, setRole] = useState<"admin" | "reviewer" | "viewer">("admin");
  const [made, setMade] = useState<ApiKeyCreated | null>(null);
  const close = () => {
    setMade(null);
    setName("");
    create.reset();
    onClose();
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMade(await create.mutateAsync({ name: name.trim(), role }));
  }

  return (
    <Dialog open={open} onClose={close} title={made ? "Copy your key now" : "New API key"} footer={made ? <Button variant="ink" onClick={close}>I saved it</Button> : undefined}>
      {made ? (
        <>
          <p>This is the only time the full key is shown. Store it in your secret manager; Folio keeps only a hash.</p>
          <Secret value={made.key} label="New API key" />
          <p className="sub">
            Use it as <code>Authorization: Bearer {made.display}</code>
          </p>
        </>
      ) : (
        <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
          <Field label="Name" hint="Where it is used, e.g. ERP sync.">
            <input value={name} required maxLength={200} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Role" hint="What the key may do, like a team member with that role." error={create.isError ? errorMessage(create.error) : null}>
            <select value={role} onChange={(e) => setRole(e.target.value as "admin" | "reviewer" | "viewer")}>
              <option value="admin">Admin</option>
              <option value="reviewer">Reviewer</option>
              <option value="viewer">Viewer (read only)</option>
            </select>
          </Field>
          <div style={{ display: "flex", gap: "var(--space-sm)", justifyContent: "flex-end" }}>
            <Button onClick={close}>Cancel</Button>
            <Button variant="ink" type="submit" busy={create.isPending}>
              Create key
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function NewHookDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateWebhook();
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<WebhookEvent[]>(["document.done", "document.needs_review"]);
  const [made, setMade] = useState<WebhookCreated | null>(null);
  const close = () => {
    setMade(null);
    setUrl("");
    create.reset();
    onClose();
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMade(await create.mutateAsync({ url: url.trim(), events }));
  }
  const err = create.error instanceof ApiError && create.error.fieldErrors.length ? create.error.fieldErrors.join("; ") : create.isError ? errorMessage(create.error) : null;

  return (
    <Dialog open={open} onClose={close} title={made ? "Copy the signing secret" : "Add endpoint"} footer={made ? <Button variant="ink" onClick={close}>I saved it</Button> : undefined}>
      {made ? (
        <>
          <p>Your receiver uses this secret to check X-Folio-Signature on every delivery. It is shown once.</p>
          <Secret value={made.secret} label="Webhook signing secret" />
        </>
      ) : (
        <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
          <Field label="Endpoint URL" error={err}>
            <input type="url" value={url} required placeholder="https://erp.example.com/folio" onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <fieldset style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: "var(--space-xs)" }}>
            <legend style={{ fontSize: "var(--text-sm)", fontWeight: 500, marginBottom: "var(--space-xs)" }}>Events</legend>
            {EVENTS.map((ev) => (
              <label key={ev} style={{ display: "flex", gap: "var(--space-xs)", alignItems: "center", fontSize: "var(--text-sm)" }}>
                <input
                  type="checkbox"
                  checked={events.includes(ev)}
                  onChange={(e) => setEvents((all) => (e.target.checked ? [...all, ev] : all.filter((x) => x !== ev)))}
                />
                <span className="fig">{ev}</span>
              </label>
            ))}
          </fieldset>
          <div style={{ display: "flex", gap: "var(--space-sm)", justifyContent: "flex-end" }}>
            <Button onClick={close}>Cancel</Button>
            <Button variant="ink" type="submit" busy={create.isPending} disabled={!events.length}>
              Add endpoint
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function Deliveries({ hook }: { hook: WebhookOut }) {
  const list = useDeliveries(hook.id);
  if (list.isPending) return <LoadingRows rows={2} />;
  if (list.isError) return <ErrorState error={list.error} />;
  if (!list.data.length) return <p className="sub body">No deliveries yet.</p>;
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Event</th>
          <th>Result</th>
          <th className="num">Attempts</th>
          <th>When</th>
        </tr>
      </thead>
      <tbody>
        {list.data.map((d) => (
          <tr key={d.id}>
            <td className="fig">{d.event}</td>
            <td>
              <Tag tone={d.status === "ok" ? "ok" : d.status === "failed" ? "fail" : "soft"}>
                {d.response_code ? `${d.response_code} ` : ""}
                {d.status}
              </Tag>
              {d.error ? <span className="sub">{d.error}</span> : null}
            </td>
            <td className="num">{d.attempts}</td>
            <td>{relativeTime(d.delivered_at ?? d.created_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function hookTag(h: WebhookOut) {
  if (!h.enabled) return <Tag tone="soft">off</Tag>;
  if (h.failed_recent) return <Tag tone="fail">{h.failed_recent} failed, retrying</Tag>;
  if (h.last_status === "ok") return <Tag tone="ok">ok</Tag>;
  if (h.last_status === "failed") return <Tag tone="fail">last delivery failed</Tag>;
  return <Tag tone="soft">{h.last_status ?? "no deliveries yet"}</Tag>;
}

export default function Integrations() {
  useTitle("API keys and webhooks");
  const { can } = useCurrent();
  const notify = useToast();
  const admin = can("admin");
  const keys = useApiKeys(admin);
  const revoke = useRevokeApiKey();
  const hooks = useWebhooks(admin);
  const update = useUpdateWebhook();
  const del = useDeleteWebhook();
  const test = useTestWebhook();
  const [keyOpen, setKeyOpen] = useState(false);
  const [hookOpen, setHookOpen] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const forbidden = (e: unknown) => e instanceof ApiError && e.status === 403;

  return (
    <>
      <PageHead
        title="API keys and webhooks"
        sub="Keys belong to the organisation. A key is shown once, then only its last four characters."
        right={
          admin ? (
            <Button variant="ink" onClick={() => setKeyOpen(true)}>
              New API key
            </Button>
          ) : null
        }
      />
      {!admin ? <p className="note">Keys and webhooks are managed by admins.</p> : null}
      <Panel title="API keys">
        {!admin ? (
          <EmptyState title="Admins only">Ask an admin to see or create API keys.</EmptyState>
        ) : keys.isPending ? (
          <LoadingRows />
        ) : keys.isError ? (
          forbidden(keys.error) ? (
            <EmptyState title="Admins only">Ask an admin to see or create API keys.</EmptyState>
          ) : (
            <ErrorState error={keys.error} onRetry={() => void keys.refetch()} />
          )
        ) : keys.data.length === 0 ? (
          <EmptyState title="No API keys" action={admin ? <Button onClick={() => setKeyOpen(true)}>New API key</Button> : undefined}>
            A key lets another system upload and read documents.
          </EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Key</th>
                <th>Role</th>
                <th>Created by</th>
                <th>Last used</th>
                <th>
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {keys.data.map((k) => (
                <tr key={k.id}>
                  <td>
                    {k.name}
                    <span className="sub">created {relativeTime(k.created_at)}</span>
                  </td>
                  <td className="fig">{k.display}</td>
                  <td>{k.role}</td>
                  <td>{k.created_by ?? "–"}</td>
                  <td>{k.revoked_at ? <Tag tone="soft">revoked</Tag> : k.last_used_at ? relativeTime(k.last_used_at) : "never"}</td>
                  <td>
                    {admin && !k.revoked_at ? (
                      <Button
                        variant="danger"
                        onClick={() => {
                          if (window.confirm(`Revoke ${k.name}? Anything using it stops working at once.`))
                            revoke.mutate(k.id, { onError: (err) => notify(errorMessage(err), "bad") });
                        }}
                      >
                        Revoke
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <div className="grid2">
        <Panel title="Webhooks" right={admin ? <Button onClick={() => setHookOpen(true)}>Add endpoint</Button> : null}>
          {!admin ? (
            <EmptyState title="Admins only">An admin can add endpoints that Folio calls when a document is done.</EmptyState>
          ) : hooks.isPending ? (
            <LoadingRows />
          ) : hooks.isError ? (
            forbidden(hooks.error) ? <EmptyState title="Admins only" /> : <ErrorState error={hooks.error} onRetry={() => void hooks.refetch()} />
          ) : hooks.data.length === 0 ? (
            <EmptyState title="No endpoints">Folio can call your system when a document is done or needs review.</EmptyState>
          ) : (
            <table className="table">
              <tbody>
                {hooks.data.map((h) => [
                  <tr key={h.id}>
                    <td>
                      {h.url}
                      <span className="sub">{h.events.join(", ")}</span>
                      {admin ? (
                        <span className="sub">
                          <label style={{ display: "inline-flex", gap: "var(--space-2xs)", alignItems: "center" }}>
                            <input
                              type="checkbox"
                              checked={h.enabled}
                              onChange={(e) => update.mutate({ id: h.id, body: { enabled: e.target.checked } }, { onError: (err) => notify(errorMessage(err), "bad") })}
                            />
                            on
                          </label>{" "}
                          ·{" "}
                          <button
                            type="button"
                            className="linklike"
                            onClick={() =>
                              test.mutate(h.id, {
                                onSuccess: (d) => {
                                  setShown(h.id);
                                  notify(`Test delivery: ${d.status}${d.response_code ? ` (${d.response_code})` : ""}.`, d.status === "failed" ? "bad" : "good");
                                },
                                onError: (err) => notify(errorMessage(err), "bad"),
                              })
                            }
                          >
                            send a test
                          </button>{" "}
                          ·{" "}
                          <button type="button" className="linklike" aria-expanded={shown === h.id} onClick={() => setShown(shown === h.id ? null : h.id)}>
                            recent deliveries
                          </button>{" "}
                          ·{" "}
                          <button
                            type="button"
                            className="linklike"
                            onClick={() => {
                              if (window.confirm(`Delete the endpoint ${h.url}?`)) del.mutate(h.id, { onError: (err) => notify(errorMessage(err), "bad") });
                            }}
                          >
                            delete
                          </button>
                        </span>
                      ) : null}
                    </td>
                    <td>{hookTag(h)}</td>
                  </tr>,
                  shown === h.id ? (
                    <tr key={`${h.id}-d`}>
                      <td colSpan={2} style={{ padding: 0 }}>
                        <Deliveries hook={h} />
                      </td>
                    </tr>
                  ) : null,
                ])}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title="Checking a webhook">
          <div className="body">
            <pre className="code">{`X-Folio-Signature: t=1766570000,v1=5d1f...
body: {"event": "document.done", "document_id": "…"}

expected = hmac_sha256(secret, t + "." + body)
accept only if equal and t is under 5 minutes old`}</pre>
          </div>
        </Panel>
      </div>
      <NewKeyDialog open={keyOpen} onClose={() => setKeyOpen(false)} />
      <NewHookDialog open={hookOpen} onClose={() => setHookOpen(false)} />
    </>
  );
}

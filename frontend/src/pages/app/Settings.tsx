/**
 * Settings, three tabs (?tab=team|usage|providers):
 *   Team        GET /v1/org/members (members + invitations), invite, change role, remove, cancel invite
 *   Billing     GET /v1/org/usage: pages against the quota, paid spend against the cap
 *   Providers   GET/PATCH /v1/org/providers: paid readers are switches, off unless the server has the key
 */
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import { useUpdateOrg } from "../../api/hooks/me";
import { useCancelInvite, useInvite, useMembers, useProviders, useRemoveMember, useUpdateMember, useUpdateProviders, useUsage } from "../../api/hooks/org";
import type { ProviderKey, ProvidersUpdate, Role } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Tabs } from "../../components/Tabs";
import { useToast } from "../../components/toast-context";
import { Button, ErrorState, Field, HBar, LoadingRows, PageHead, Panel, Tag } from "../../components/ui";
import { formatCount, formatDate, formatMoney, formatPercent, humanize } from "../../lib/format";
import { ROLE_CAN } from "../../lib/roles";
import { useTitle } from "../../lib/useTitle";

type TabKey = "team" | "usage" | "providers";

const SWITCH: Partial<Record<ProviderKey, keyof ProvidersUpdate>> = {
  llm: "llm_enabled",
  vlm: "vlm_enabled",
  embeddings: "embeddings_enabled",
  rerank: "rerank_enabled",
};

function OrgName() {
  const { membership, can } = useCurrent();
  const update = useUpdateOrg();
  const notify = useToast();
  const [name, setName] = useState(membership?.org.name ?? "");
  if (!membership) return null;
  const owner = can("owner");
  return (
    <Panel title="Organisation">
      <form
        className="body filters"
        onSubmit={(e) => {
          e.preventDefault();
          update.mutate({ name: name.trim() }, { onSuccess: () => notify("Name saved.", "good"), onError: (err) => notify(errorMessage(err), "bad") });
        }}
      >
        <Field label="Name" hint={`Region ${membership.org.region}, created ${formatDate(membership.org.created_at)}. ${owner ? "" : "Only the owner can rename it."}`}>
          <input value={name} readOnly={!owner} minLength={2} maxLength={200} onChange={(e) => setName(e.target.value)} />
        </Field>
        {owner ? (
          <Button type="submit" busy={update.isPending} disabled={name.trim() === membership.org.name || name.trim().length < 2}>
            Save name
          </Button>
        ) : null}
      </form>
    </Panel>
  );
}

function Team() {
  const { me, can } = useCurrent();
  const notify = useToast();
  const members = useMembers();
  const invite = useInvite();
  const cancel = useCancelInvite();
  const change = useUpdateMember();
  const remove = useRemoveMember();
  const admin = can("admin");
  const owner = can("owner");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");
  const roles: Role[] = owner ? ["owner", "admin", "reviewer", "viewer"] : ["admin", "reviewer", "viewer"];

  function submit(e: FormEvent) {
    e.preventDefault();
    invite.mutate(
      { email: email.trim(), role },
      {
        onSuccess: () => {
          notify(`Invitation sent to ${email.trim()}.`, "good");
          setEmail("");
        },
        onError: (err) => notify(errorMessage(err), "bad"),
      },
    );
  }

  return (
    <Panel title="Team">
      {admin ? (
        <form className="body filters" onSubmit={submit} style={{ borderBottom: "1px solid var(--color-rule)", alignItems: "flex-end" }}>
          <Field label="Invite by email">
            <input type="email" value={email} required onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" />
          </Field>
          <Field label="Role">
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {roles.map((r) => (
                <option key={r} value={r}>
                  {humanize(r, true)}
                </option>
              ))}
            </select>
          </Field>
          <Button variant="ink" type="submit" busy={invite.isPending}>
            Invite
          </Button>
        </form>
      ) : null}
      {members.isPending ? (
        <LoadingRows />
      ) : members.isError ? (
        <ErrorState error={members.error} onRetry={() => void members.refetch()} />
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Email</th>
              <th>Role</th>
              <th>Can</th>
              {admin ? (
                <th>
                  <span className="visually-hidden">Actions</span>
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {members.data.map((m) => {
              const self = m.user_id === me.user.id;
              const editable = admin && m.status === "active" && !self && (owner || m.role !== "owner");
              return (
                <tr key={m.user_id ?? m.invitation_id ?? m.email}>
                  <td>
                    {m.status === "invited" ? m.email : m.name || m.email}
                    {self ? <span className="sub">you</span> : null}
                  </td>
                  <td>{m.status === "invited" ? <Tag tone="soft">invited</Tag> : m.email}</td>
                  <td>
                    {editable ? (
                      <select
                        className="cell-input"
                        aria-label={`Role of ${m.email}`}
                        value={m.role}
                        onChange={(e) =>
                          change.mutate(
                            { userId: m.user_id!, body: { role: e.target.value as Role } },
                            { onError: (err) => notify(errorMessage(err), "bad") },
                          )
                        }
                      >
                        {roles.map((r) => (
                          <option key={r} value={r}>
                            {humanize(r, true)}
                          </option>
                        ))}
                      </select>
                    ) : (
                      humanize(m.role, true)
                    )}
                  </td>
                  <td>{ROLE_CAN[m.role]}</td>
                  {admin ? (
                    <td>
                      {m.status === "invited" && m.invitation_id ? (
                        <Button onClick={() => cancel.mutate(m.invitation_id!, { onError: (err) => notify(errorMessage(err), "bad") })}>Cancel invite</Button>
                      ) : editable ? (
                        <Button
                          variant="danger"
                          onClick={() => {
                            if (window.confirm(`Remove ${m.email} from the organisation?`))
                              remove.mutate(m.user_id!, { onError: (err) => notify(errorMessage(err), "bad") });
                          }}
                        >
                          Remove
                        </Button>
                      ) : null}
                    </td>
                  ) : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

function Usage() {
  const usage = useUsage();
  if (usage.isPending)
    return (
      <section className="panel">
        <LoadingRows />
      </section>
    );
  if (usage.isError)
    return (
      <section className="panel">
        <ErrorState error={usage.error} onRetry={() => void usage.refetch()} />
      </section>
    );
  const u = usage.data;
  const pageShare = u.page_quota ? u.pages / u.page_quota : 0;
  const spendShare = u.spend_cap_usd ? u.cost_usd / u.spend_cap_usd : 0;
  return (
    <Panel title={`Billing and usage, ${u.month}`} right={<span className="sub">{humanize(u.plan, true)} plan</span>}>
      <div className="body" style={{ display: "grid", gap: "var(--space-md)" }}>
        <div className="hbars">
          <HBar label={`Pages, ${formatCount(u.pages)} of ${formatCount(u.page_quota)}`} share={pageShare} figure={formatPercent(pageShare, 0)} />
          <HBar
            label={`Paid model spend, ${formatMoney(u.cost_usd)} of ${formatMoney(u.spend_cap_usd)} cap`}
            share={spendShare}
            figure={u.spend_cap_usd ? formatPercent(spendShare, 0) : "no cap"}
          />
        </div>
        <p className="sub">
          {formatCount(u.documents)} documents this month. At the cap, paid readers switch off and documents fall back to the free path. They are
          never silently skipped.
        </p>
      </div>
      {u.days.length ? (
        <details className="states body">
          <summary>Per day</summary>
          <table className="table">
            <thead>
              <tr>
                <th>Day</th>
                <th className="num">Pages</th>
                <th className="num">Documents</th>
                <th className="num">Spend</th>
              </tr>
            </thead>
            <tbody>
              {u.days.map((d) => (
                <tr key={d.day}>
                  <td>{formatDate(d.day)}</td>
                  <td className="num">{formatCount(d.pages)}</td>
                  <td className="num">{formatCount(d.documents)}</td>
                  <td className="num">{formatMoney(d.cost_usd, { precise: true })}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ) : null}
    </Panel>
  );
}

function Providers() {
  const { can } = useCurrent();
  const notify = useToast();
  const providers = useProviders();
  const usage = useUsage();
  const update = useUpdateProviders();
  const admin = can("admin");
  const [cap, setCap] = useState("");
  useEffect(() => {
    if (usage.data) setCap(String(usage.data.spend_cap_usd));
  }, [usage.data]);

  if (providers.isPending)
    return (
      <section className="panel">
        <LoadingRows />
      </section>
    );
  if (providers.isError)
    return (
      <section className="panel">
        <ErrorState error={providers.error} onRetry={() => void providers.refetch()} />
      </section>
    );
  // Free readers that are set up and have no switch are listed together, as in the mockup; every other
  // provider gets its own row with its switch or the reason it cannot be used.
  const always = providers.data.filter((p) => !p.paid && p.configured && !SWITCH[p.key]);
  const rest = providers.data.filter((p) => !always.includes(p));

  return (
    <Panel title="Providers" right={<span className="sub">all paid ones off by default</span>}>
      <table className="table">
        <tbody>
          {always.length ? (
            <tr>
              <td>{always.map((p) => p.name).join(", ")}</td>
              <td>
                <Tag tone="ok">free, always on</Tag>
              </td>
            </tr>
          ) : null}
          {rest.map((p) => {
            const field = SWITCH[p.key];
            return (
              <tr key={p.key}>
                <td>
                  {p.name} {p.paid ? <Tag tone="soft">paid</Tag> : <Tag>free</Tag>}
                  {p.note ? <span className="sub">{p.note}</span> : null}
                </td>
                <td>
                  {!p.configured ? (
                    <Tag tone="soft" title={p.paid ? "The server has no key for this provider" : "Not set up on this server"}>
                      {p.paid ? "needs a key" : "not set up"}
                    </Tag>
                  ) : field ? (
                    <label style={{ display: "inline-flex", gap: "var(--space-xs)", alignItems: "center", fontSize: "var(--text-sm)" }}>
                      <input
                        type="checkbox"
                        aria-label={`${p.name} on`}
                        checked={p.enabled}
                        disabled={!admin || update.isPending}
                        onChange={(e) => update.mutate({ [field]: e.target.checked }, { onError: (err) => notify(errorMessage(err), "bad") })}
                      />
                      {p.enabled ? "on" : "off"}
                    </label>
                  ) : (
                    <Tag tone={p.enabled ? "ok" : "soft"}>{p.enabled ? "on" : "configured"}</Tag>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <form
        className="body filters"
        style={{ borderTop: "1px solid var(--color-rule)", alignItems: "flex-end" }}
        onSubmit={(e) => {
          e.preventDefault();
          update.mutate({ spend_cap_usd: Number(cap) }, { onSuccess: () => notify("Spend cap saved.", "good"), onError: (err) => notify(errorMessage(err), "bad") });
        }}
      >
        <Field label="Monthly spend cap (USD)" hint="Paid readers stop at this amount. 0 keeps them off.">
          <input type="number" min={0} max={1000} step="0.01" value={cap} readOnly={!admin} onChange={(e) => setCap(e.target.value)} />
        </Field>
        {admin ? (
          <Button type="submit" busy={update.isPending} disabled={cap === "" || Number(cap) === usage.data?.spend_cap_usd}>
            Save cap
          </Button>
        ) : null}
      </form>
      {!admin ? <p className="body sub">Only admins can switch providers.</p> : null}
    </Panel>
  );
}

export default function Settings() {
  useTitle("Settings");
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: TabKey = raw === "usage" || raw === "providers" ? raw : "team";
  return (
    <>
      <PageHead title="Settings" sub="Team, billing and usage, and which readers may spend money." />
      <Tabs<TabKey>
        label="Settings"
        value={tab}
        onChange={(k) => setParams(k === "team" ? {} : { tab: k }, { replace: true })}
        items={[
          { key: "team", label: "Team" },
          { key: "usage", label: "Billing and usage" },
          { key: "providers", label: "Providers" },
        ]}
      />
      {tab === "team" ? (
        <>
          <Team />
          <OrgName />
        </>
      ) : tab === "usage" ? (
        <Usage />
      ) : (
        <Providers />
      )}
    </>
  );
}

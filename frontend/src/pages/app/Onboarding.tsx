/**
 * First run: make the organisation (POST /v1/orgs seeds the template's schemas and rules), then invite the
 * team (POST /v1/org/invitations). Shown without the sidebar, as in the mockup.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessage } from "../../api/client";
import { keys } from "../../api/hooks/keys";
import { useCreateOrg } from "../../api/hooks/me";
import { useInvite } from "../../api/hooks/org";
import { setOrgId } from "../../api/session";
import type { MemberOut, OrgTemplate, Role } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Button, Field, Tag } from "../../components/ui";
import { useTitle } from "../../lib/useTitle";

const TEMPLATES: { key: OrgTemplate; title: string; text: string }[] = [
  { key: "invoice", title: "Invoice", text: "14 fields, line items, checks for arithmetic, duplicates, dates and your vendor list." },
  { key: "insurance_claim", title: "Insurance claim", text: "A case of claim form, policy, invoices and a medical report, with 5 cross-document checks." },
  { key: "blank", title: "Start blank", text: "Define your own document type and fields." },
];

function OrgStep({ onDone }: { onDone: () => void }) {
  const create = useCreateOrg();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [region, setRegion] = useState<"us-east" | "eu-west">("us-east");
  const [template, setTemplate] = useState<OrgTemplate>("invoice");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const org = await create.mutateAsync({ name: name.trim(), region, template });
    setOrgId(org.id);
    await qc.invalidateQueries({ queryKey: keys.me });
    onDone();
  }

  return (
    <>
      <div>
        <h1>Set up your organisation</h1>
        <p style={{ color: "var(--color-muted)", marginTop: "var(--space-2xs)" }}>
          Everything your team uploads belongs to this organisation. Other organisations can never see it.
        </p>
      </div>
      <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
        <div className="grid2">
          <Field label="Organisation name">
            <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={200} autoComplete="organization" />
          </Field>
          <Field label="Data region" hint="Where originals and data are stored.">
            <select value={region} onChange={(e) => setRegion(e.target.value as "us-east" | "eu-west")}>
              <option value="us-east">United States (east)</option>
              <option value="eu-west">European Union (west)</option>
            </select>
          </Field>
        </div>
        <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="field">
          <legend style={{ fontSize: "var(--text-sm)", fontWeight: 500, marginBottom: "var(--space-xs)" }}>Start from a template</legend>
          <div className="templates">
            {TEMPLATES.map((t) => (
              <label key={t.key} className="stock">
                <input type="radio" name="template" checked={template === t.key} onChange={() => setTemplate(t.key)} />
                <strong>{t.title}</strong>
                <span>{t.text}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {create.isError ? (
          <p className="error-text" role="alert">
            {errorMessage(create.error)}
          </p>
        ) : null}
        <div style={{ display: "flex", gap: "var(--space-sm)" }}>
          <Button variant="ink" small={false} type="submit" busy={create.isPending}>
            Continue
          </Button>
        </div>
      </form>
    </>
  );
}

function InviteStep() {
  const invite = useInvite();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");
  const [sent, setSent] = useState<MemberOut[]>([]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const m = await invite.mutateAsync({ email: email.trim(), role });
    setSent((s) => [...s, m]);
    setEmail("");
  }

  return (
    <>
      <div>
        <h1>Invite your team</h1>
        <p style={{ color: "var(--color-muted)", marginTop: "var(--space-2xs)" }}>
          Reviewers approve and correct documents; admins also edit schemas, rules and keys. You can do this later in Settings.
        </p>
      </div>
      <form className="form" onSubmit={(e) => void submit(e).catch(() => undefined)}>
        <div className="grid2">
          <Field label="Work email">
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Field label="Role">
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="reviewer">Reviewer</option>
              <option value="admin">Admin</option>
              <option value="viewer">Viewer</option>
            </select>
          </Field>
        </div>
        {invite.isError ? (
          <p className="error-text" role="alert">
            {errorMessage(invite.error)}
          </p>
        ) : null}
        <div style={{ display: "flex", gap: "var(--space-sm)", flexWrap: "wrap" }}>
          <Button type="submit" small={false} busy={invite.isPending}>
            Send invitation
          </Button>
          <Button variant="ink" small={false} onClick={() => nav("/app/upload")}>
            {sent.length ? "Done, upload a document" : "Skip, upload a document"}
          </Button>
        </div>
      </form>
      {sent.length ? (
        <section className="panel">
          <table className="table">
            <tbody>
              {sent.map((m) => (
                <tr key={m.invitation_id ?? m.email}>
                  <td>{m.email}</td>
                  <td>{m.role}</td>
                  <td>
                    <Tag tone="soft">invited</Tag>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
    </>
  );
}

export default function Onboarding() {
  useTitle("Set up your organisation");
  const { me } = useCurrent();
  const [step, setStep] = useState<2 | 3>(me.memberships.length ? 3 : 2);
  return (
    <div className="app-root">
      <main className="onb">
        <Link to="/" style={{ fontWeight: 600, fontSize: "var(--text-lg)", textDecoration: "none" }}>
          Folio
        </Link>
        <ol className="stepper">
          <li>1 Account</li>
          <li aria-current={step === 2 ? "step" : undefined}>2 Organisation and template</li>
          <li aria-current={step === 3 ? "step" : undefined}>3 Invite your team</li>
        </ol>
        {step === 2 ? <OrgStep onDone={() => setStep(3)} /> : <InviteStep />}
      </main>
    </div>
  );
}

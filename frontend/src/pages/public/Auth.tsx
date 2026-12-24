/**
 * Sign up, log in, forgot and reset password. With Supabase these use email + password; when the server
 * runs AUTH_MODE=dev there are no passwords: "continue as <email>" stores the email and every request sends
 * it as X-Dev-User.
 */
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import { useAuth } from "../../auth/context";
import { Spinner } from "../../components/ui";
import { useTitle } from "../../lib/useTitle";

function Card({
  title,
  sub,
  children,
  alt,
  onSubmit,
}: {
  title: string;
  sub: string;
  children?: ReactNode;
  alt?: ReactNode;
  onSubmit?: (e: FormEvent) => void;
}) {
  const Root = onSubmit ? "form" : "div";
  return (
    <Root className="stock auth-card" onSubmit={onSubmit}>
      <Link className="mark" to="/">
        Folio
      </Link>
      <h1>{title}</h1>
      <p>{sub}</p>
      {children}
      {alt ? <p className="alt">{alt}</p> : null}
    </Root>
  );
}

function AuthField(props: {
  id: string;
  label: string;
  type: string;
  autoComplete: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
  minLength?: number;
}) {
  return (
    <div className="field">
      <label htmlFor={props.id}>{props.label}</label>
      <input
        id={props.id}
        type={props.type}
        autoComplete={props.autoComplete}
        value={props.value}
        required
        minLength={props.minLength}
        aria-describedby={props.hint ? `${props.id}-hint` : undefined}
        onChange={(e) => props.onChange(e.target.value)}
      />
      {props.hint ? (
        <span className="hint" id={`${props.id}-hint`}>
          {props.hint}
        </span>
      ) : null}
    </div>
  );
}

function useNext(): string {
  const [params] = useSearchParams();
  const next = params.get("next");
  return next && next.startsWith("/app") ? next : "/app";
}

function Waiting() {
  const { status, problem } = useAuth();
  if (status === "unavailable")
    return (
      <Card title="Sign-in is not available" sub={problem ?? "The server did not answer."}>
        <button className="btn btn--card" type="button" onClick={() => window.location.reload()}>
          Try again
        </button>
      </Card>
    );
  return (
    <Card title="One moment" sub="Checking how this server signs people in.">
      <Spinner />
    </Card>
  );
}

function DevNote() {
  return <p className="note">This server runs in dev mode: no passwords, the email you type is who you are.</p>;
}

export function Login() {
  useTitle("Log in");
  const auth = useAuth();
  const nav = useNavigate();
  const next = useNext();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (auth.status === "signed_in") return <Navigate to={next} replace />;
  if (auth.status === "loading" || auth.status === "unavailable") return <Waiting />;
  const dev = auth.mode === "dev";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.signIn(email, password);
      nav(next, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
      <Card
        onSubmit={submit}
        title="Log in"
        sub="Welcome back."
        alt={
          dev ? (
            <>
              New here? <Link to="/signup">Sign up</Link>
            </>
          ) : (
            <>
              <Link to="/forgot">Forgot your password?</Link> New here? <Link to="/signup">Sign up</Link>
            </>
          )
        }
      >
        <AuthField id="email" label="Work email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        {dev ? null : (
          <AuthField id="pw" label="Password" type="password" autoComplete="current-password" value={password} onChange={setPassword} />
        )}
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn btn--ink" type="submit" disabled={busy}>
          {busy ? <Spinner label="" /> : null}
          {dev ? `Continue as ${email.trim() || "…"}` : "Log in"}
        </button>
        {dev ? <DevNote /> : null}
      </Card>
  );
}

export function Signup() {
  useTitle("Sign up");
  const auth = useAuth();
  const nav = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);

  if (auth.status === "signed_in") return <Navigate to="/app" replace />;
  if (auth.status === "loading" || auth.status === "unavailable") return <Waiting />;
  const dev = auth.mode === "dev";

  if (confirm)
    return (
      <Card title="Check your email" sub={`We sent a link to ${email}. Open it to finish making your account.`} alt={<Link to="/login">Back to log in</Link>}/>
    );

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const mustConfirm = await auth.signUp(name.trim(), email, password);
      if (mustConfirm) setConfirm(true);
      else nav("/app/onboarding", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
      <Card
        onSubmit={submit}
        title="Make your account"
        sub="Then create your organisation and pick a template."
        alt={
          <>
            Have an account? <Link to="/login">Log in</Link>
          </>
        }
      >
        <AuthField id="name" label="Your name" type="text" autoComplete="name" value={name} onChange={setName} />
        <AuthField id="email" label="Work email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        {dev ? null : (
          <AuthField
            id="pw"
            label="Password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={setPassword}
            minLength={12}
            hint="At least 12 characters."
          />
        )}
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn btn--ink" type="submit" disabled={busy}>
          {busy ? <Spinner label="" /> : null}
          {dev ? `Continue as ${email.trim() || "…"}` : "Create account"}
        </button>
        {dev ? <DevNote /> : null}
      </Card>
  );
}

export function Forgot() {
  useTitle("Forgot password");
  const auth = useAuth();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (auth.status === "loading" || auth.status === "unavailable") return <Waiting />;
  if (auth.mode === "dev")
    return (
      <Card title="No passwords in dev mode" sub="This server signs you in by email only, so there is nothing to reset." alt={<Link to="/login">Back to log in</Link>}/>
    );
  if (sent)
    return (
      <Card title="Check your email" sub={`If ${email} has an account, a reset link is on its way. It works for one hour.`} alt={<Link to="/login">Back to log in</Link>}/>
    );

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.sendReset(email);
      setSent(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
      <Card
        onSubmit={submit} title="Reset your password" sub="We send a link to your email. It works for one hour." alt={<Link to="/login">Back to log in</Link>}>
        <AuthField id="email" label="Work email" type="email" autoComplete="email" value={email} onChange={setEmail} />
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn btn--ink" type="submit" disabled={busy}>
          {busy ? <Spinner label="" /> : null}
          Send reset link
        </button>
      </Card>
  );
}

export function Reset() {
  useTitle("Set a new password");
  const auth = useAuth();
  const nav = useNavigate();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (auth.status === "loading" || auth.status === "unavailable") return <Waiting />;
  if (auth.mode === "dev")
    return (
      <Card title="No passwords in dev mode" sub="This server signs you in by email only." alt={<Link to="/login">Back to log in</Link>}/>
    );
  if (auth.status !== "signed_in")
    return (
      <Card title="This link has expired" sub="Reset links work once, for one hour. Ask for a new one." alt={<Link to="/forgot">Send a new link</Link>}/>
    );

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== again) {
      setError("The two passwords are not the same.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await auth.updatePassword(password);
      nav("/app", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
      <Card
        onSubmit={submit} title="Set a new password" sub={`For ${auth.email ?? "your account"}.`}>
        <AuthField id="pw" label="New password" type="password" autoComplete="new-password" value={password} onChange={setPassword} minLength={12} hint="At least 12 characters." />
        <AuthField id="pw2" label="The same again" type="password" autoComplete="new-password" value={again} onChange={setAgain} minLength={12} />
        {error ? (
          <p className="error-text" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn btn--ink" type="submit" disabled={busy}>
          {busy ? <Spinner label="" /> : null}
          Save password
        </button>
      </Card>
  );
}

/**
 * One sign-in interface over two backends, picked by GET /v1/auth/config:
 *
 *   mode "supabase" ─▶ supabase-js: signUp / signInWithPassword / resetPasswordForEmail / updateUser
 *                      session.access_token ─▶ "Authorization: Bearer <jwt>" on every /v1 call
 *   mode "dev"      ─▶ no passwords: "continue as <email>" ─▶ "X-Dev-User: <email>" on every /v1 call
 *
 * Pages only call useAuth(); they never know which mode is running.
 */
import type { SupabaseClient } from "@supabase/supabase-js";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, errorMessage } from "../api/client";
import { setCredentials, setOrgId } from "../api/session";
import type { AuthConfig } from "../api/types";
import { AuthContext, type Auth, type AuthMode, type AuthStatus } from "./context";

const DEV_KEY = "folio.devUser";

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [email, setEmail] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [recovering, setRecovering] = useState(false);
  const supabase = useRef<SupabaseClient | null>(null);

  useEffect(() => {
    let cancelled = false;
    let unsubscribe: (() => void) | undefined;
    (async () => {
      let cfg: AuthConfig;
      try {
        cfg = await api.get<AuthConfig>("/v1/auth/config");
      } catch (err) {
        if (cancelled) return;
        setProblem(`Sign-in is not available: ${errorMessage(err)}`);
        setStatus("unavailable");
        return;
      }
      if (cancelled) return;
      setMode(cfg.mode);
      if (cfg.mode === "dev") {
        const saved = localStorage.getItem(DEV_KEY);
        if (saved) {
          setCredentials({ kind: "dev", email: saved });
          setEmail(saved);
          setStatus("signed_in");
        } else setStatus("signed_out");
        return;
      }
      if (!cfg.supabase_url || !cfg.supabase_anon_key) {
        setProblem("The server is in Supabase mode but has no Supabase URL or key.");
        setStatus("unavailable");
        return;
      }
      // Loaded only in Supabase mode, so the dev build does not pay for it up front.
      const { createClient } = await import("@supabase/supabase-js");
      if (cancelled) return;
      const client = createClient(cfg.supabase_url, cfg.supabase_anon_key);
      supabase.current = client;
      const { data } = client.auth.onAuthStateChange((event, session) => {
        if (event === "PASSWORD_RECOVERY") setRecovering(true);
        if (session) {
          setCredentials({ kind: "bearer", token: session.access_token });
          setEmail(session.user.email ?? null);
          setStatus("signed_in");
        } else {
          setCredentials(null);
          setEmail(null);
          setStatus("signed_out");
        }
      });
      unsubscribe = () => data.subscription.unsubscribe();
      const { data: s } = await client.auth.getSession();
      if (cancelled) return;
      if (s.session) {
        setCredentials({ kind: "bearer", token: s.session.access_token });
        setEmail(s.session.user.email ?? null);
        setStatus("signed_in");
      } else setStatus("signed_out");
    })();
    return () => {
      cancelled = true;
      unsubscribe?.();
    };
  }, []);

  const signIn = useCallback(
    async (address: string, password: string) => {
      const clean = address.trim().toLowerCase();
      if (mode === "dev") {
        localStorage.setItem(DEV_KEY, clean);
        setCredentials({ kind: "dev", email: clean });
        qc.clear();
        setEmail(clean);
        setStatus("signed_in");
        return;
      }
      const client = supabase.current;
      if (!client) throw new Error("Sign-in is not ready yet.");
      const { error } = await client.auth.signInWithPassword({ email: clean, password });
      if (error) throw new Error(error.message);
      qc.clear();
    },
    [mode, qc],
  );

  const signUp = useCallback(
    async (name: string, address: string, password: string) => {
      if (mode === "dev") {
        await signIn(address, password);
        return false;
      }
      const client = supabase.current;
      if (!client) throw new Error("Sign-up is not ready yet.");
      const { data, error } = await client.auth.signUp({
        email: address.trim().toLowerCase(),
        password,
        options: { data: { name }, emailRedirectTo: `${window.location.origin}/app/onboarding` },
      });
      if (error) throw new Error(error.message);
      return !data.session;
    },
    [mode, signIn],
  );

  const sendReset = useCallback(
    async (address: string) => {
      const client = supabase.current;
      if (mode !== "supabase" || !client) throw new Error("Password reset needs Supabase sign-in; this server runs in dev mode.");
      const { error } = await client.auth.resetPasswordForEmail(address.trim().toLowerCase(), {
        redirectTo: `${window.location.origin}/reset`,
      });
      if (error) throw new Error(error.message);
    },
    [mode],
  );

  const updatePassword = useCallback(
    async (password: string) => {
      const client = supabase.current;
      if (mode !== "supabase" || !client) throw new Error("Passwords are not used in dev mode.");
      const { error } = await client.auth.updateUser({ password });
      if (error) throw new Error(error.message);
      setRecovering(false);
    },
    [mode],
  );

  const signOut = useCallback(async () => {
    if (mode === "dev") localStorage.removeItem(DEV_KEY);
    else await supabase.current?.auth.signOut();
    setCredentials(null);
    setOrgId(null);
    qc.clear();
    setEmail(null);
    setStatus("signed_out");
  }, [mode, qc]);

  const value = useMemo<Auth>(
    () => ({ status, mode, email, problem, recovering, signIn, signUp, sendReset, updatePassword, signOut }),
    [status, mode, email, problem, recovering, signIn, signUp, sendReset, updatePassword, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

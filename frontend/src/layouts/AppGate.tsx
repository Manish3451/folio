/**
 * Everything under /app passes through here first:
 *
 *   not signed in ─────────────▶ /login?next=<this page>
 *   signed in, GET /v1/me
 *     no memberships ──────────▶ /app/onboarding (make an org)
 *     stored X-Org-Id not mine ─▶ fall back to the org the server picked
 *   ─▶ <Outlet/> with useCurrent() = { me, role, can(), switchOrg() }
 */
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { useMe } from "../api/hooks/me";
import { ApiError } from "../api/client";
import { getOrgId, setOrgId } from "../api/session";
import { useAuth } from "../auth/context";
import { CurrentContext, makeCan, type Current } from "../auth/current";
import { Button, ErrorState, Spinner } from "../components/ui";

function FullPage({ children }: { children: React.ReactNode }) {
  return (
    <div className="app-root" style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
      {children}
    </div>
  );
}

export function AppGate() {
  const auth = useAuth();
  const location = useLocation();
  const qc = useQueryClient();
  const me = useMe(auth.status === "signed_in");

  const switchOrg = useCallback(
    async (orgId: string) => {
      setOrgId(orgId);
      // every cached list belongs to the old org: drop them all and fetch again for the new one
      await qc.resetQueries();
    },
    [qc],
  );

  // A remembered org the user no longer belongs to: use the server's choice instead.
  const data = me.data;
  useEffect(() => {
    if (!data) return;
    const stored = getOrgId();
    const mine = data.memberships.some((m) => m.org.id === stored);
    if (!mine && data.current_org_id && stored !== data.current_org_id) setOrgId(data.current_org_id);
  }, [data]);

  const current = useMemo<Current | null>(() => {
    if (!data) return null;
    const membership = data.memberships.find((m) => m.org.id === data.current_org_id) ?? null;
    return { me: data, membership, role: data.role, can: makeCan(data.role), switchOrg };
  }, [data, switchOrg]);

  if (auth.status === "loading")
    return (
      <FullPage>
        <Spinner />
      </FullPage>
    );
  if (auth.status === "unavailable")
    return (
      <FullPage>
        <div className="panel" style={{ maxWidth: 480 }}>
          <ErrorState title="Sign-in is not available" error={new Error(auth.problem ?? "The server did not answer.")} onRetry={() => window.location.reload()} />
        </div>
      </FullPage>
    );
  if (auth.status === "signed_out") {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (me.isPending)
    return (
      <FullPage>
        <Spinner />
      </FullPage>
    );
  if (me.isError || !current) {
    const unauthorised = me.error instanceof ApiError && me.error.status === 401;
    return (
      <FullPage>
        <div className="panel" style={{ maxWidth: 480 }}>
          <ErrorState title={unauthorised ? "Your session has ended" : "Could not load your account"} error={me.error} onRetry={() => void me.refetch()} />
          <div className="decide" style={{ justifyContent: "center" }}>
            <Button onClick={() => void auth.signOut()}>Sign out</Button>
          </div>
        </div>
      </FullPage>
    );
  }
  const onboarding = location.pathname.startsWith("/app/onboarding");
  if (current.me.memberships.length === 0 && !onboarding) return <Navigate to="/app/onboarding" replace />;

  return (
    <CurrentContext.Provider value={current}>
      <Outlet />
    </CurrentContext.Provider>
  );
}

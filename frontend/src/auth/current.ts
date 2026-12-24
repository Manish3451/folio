import { createContext, useContext } from "react";
import type { Me, MembershipOut, Role } from "../api/types";
import { atLeast } from "../lib/roles";

/** The signed-in user in the org this tab works in. Provided by AppGate to every /app page. */
export interface Current {
  me: Me;
  membership: MembershipOut | null;
  role: Role | null;
  /** can("admin") is true for admins and owners. */
  can: (needed: Role) => boolean;
  switchOrg: (orgId: string) => Promise<void>;
}

export const CurrentContext = createContext<Current | null>(null);

export function useCurrent(): Current {
  const ctx = useContext(CurrentContext);
  if (!ctx) throw new Error("useCurrent must be used inside the app gate");
  return ctx;
}

export function makeCan(role: Role | null) {
  return (needed: Role) => atLeast(role, needed);
}

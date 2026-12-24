import type { Role } from "../api/types";

/**
 * Who may do what (mirrors CONTRACTS):
 *   viewer   read
 *   reviewer + review, ask, upload
 *   admin    + schemas, rules, keys, webhooks, evals, providers, members
 *   owner    + org settings, billing
 * The server enforces this; the UI only hides or disables what would be refused.
 */
const RANK: Record<Role, number> = { viewer: 0, reviewer: 1, admin: 2, owner: 3 };

export function atLeast(role: Role | null | undefined, needed: Role): boolean {
  if (!role) return false;
  return RANK[role] >= RANK[needed];
}

export const ROLE_CAN: Record<Role, string> = {
  owner: "everything, billing",
  admin: "schemas, rules, keys, members",
  reviewer: "upload, ask, approve and correct",
  viewer: "read only",
};

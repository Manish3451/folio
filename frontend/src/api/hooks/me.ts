import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { AuthConfig, Health, Me, OrgCreate, OrgOut, OrgUpdate } from "../types";
import { keys } from "./keys";

/** Open endpoint: tells the login pages whether to use Supabase or the dev "continue as" form. */
export function useAuthConfig() {
  return useQuery({ queryKey: keys.authConfig, queryFn: () => api.get<AuthConfig>("/v1/auth/config"), staleTime: Infinity });
}

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: () => api.get<Health>("/v1/health"), staleTime: 60_000 });
}

/** The signed-in user, their memberships and their role in the current org. */
export function useMe(enabled = true) {
  return useQuery({ queryKey: keys.me, queryFn: () => api.get<Me>("/v1/me"), enabled, staleTime: 60_000 });
}

export function useCreateOrg() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OrgCreate) => api.post<OrgOut>("/v1/orgs", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.me }),
  });
}

export function useUpdateOrg() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OrgUpdate) => api.patch<OrgOut>("/v1/org", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.me }),
  });
}

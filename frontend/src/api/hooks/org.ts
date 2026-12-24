import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type {
  InvitationCreate,
  MemberOut,
  MemberUpdate,
  ProviderStatus,
  ProvidersUpdate,
  UsageOut,
} from "../types";
import { keys } from "./keys";

export function useMembers() {
  return useQuery({ queryKey: keys.members, queryFn: () => api.get<MemberOut[]>("/v1/org/members") });
}

export function useInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: InvitationCreate) => api.post<MemberOut>("/v1/org/invitations", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members }),
  });
}

export function useCancelInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: string) => api.del(`/v1/org/invitations/${invitationId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members }),
  });
}

export function useUpdateMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, body }: { userId: string; body: MemberUpdate }) =>
      api.patch<MemberOut>(`/v1/org/members/${userId}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members }),
  });
}

export function useRemoveMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) => api.del(`/v1/org/members/${userId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.members }),
  });
}

export function useUsage(month?: string) {
  return useQuery({ queryKey: keys.usage(month), queryFn: () => api.get<UsageOut>("/v1/org/usage", { month }) });
}

export function useProviders() {
  return useQuery({ queryKey: keys.providers, queryFn: () => api.get<ProviderStatus[]>("/v1/org/providers") });
}

export function useUpdateProviders() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ProvidersUpdate) => api.patch<ProviderStatus[]>("/v1/org/providers", body),
    onSuccess: (data) => {
      qc.setQueryData(keys.providers, data);
      void qc.invalidateQueries({ queryKey: ["org", "usage"] });
      void qc.invalidateQueries({ queryKey: keys.askModes });
    },
  });
}

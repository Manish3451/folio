import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { CaseCreate, CaseDetail, CaseSummary } from "../types";
import { isInFlight } from "./documents";
import { keys } from "./keys";

export function useCases() {
  return useQuery({ queryKey: keys.cases, queryFn: () => api.get<CaseSummary[]>("/v1/cases"), refetchInterval: 30_000 });
}

export function useCase(id: string | undefined) {
  return useQuery({
    queryKey: keys.case(id ?? ""),
    queryFn: () => api.get<CaseDetail>(`/v1/cases/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.items.some((d) => isInFlight(d.status)) ? 4000 : false),
  });
}

export function useCreateCase() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CaseCreate) => api.post<CaseSummary>("/v1/cases", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.cases }),
  });
}

export function useRecheckCase(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<CaseDetail>(`/v1/cases/${id}/checks`),
    onSuccess: (data) => {
      qc.setQueryData(keys.case(id), data);
      void qc.invalidateQueries({ queryKey: keys.cases });
    },
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { RuleCheckInfo, RuleIn, RuleOut, RuleTestRequest, RuleTestResult } from "../types";
import { keys } from "./keys";

export function useRules(docType: string | undefined) {
  return useQuery({
    queryKey: keys.rules(docType),
    queryFn: () => api.get<RuleOut[]>("/v1/rules", { doc_type: docType }),
    enabled: !!docType,
  });
}

export function useRuleCatalog() {
  return useQuery({ queryKey: keys.catalog, queryFn: () => api.get<RuleCheckInfo[]>("/v1/rules/catalog"), staleTime: Infinity });
}

export function useSaveRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: string; body: RuleIn }) =>
      id ? api.put<RuleOut>(`/v1/rules/${id}`, body) : api.post<RuleOut>("/v1/rules", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules"] }),
  });
}

export function useDeleteRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/v1/rules/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules"] }),
  });
}

/** Dry run: how would this rule change the last N documents? Nothing is saved. */
export function useTestRule() {
  return useMutation({ mutationFn: (body: RuleTestRequest) => api.post<RuleTestResult>("/v1/rules/test", body) });
}

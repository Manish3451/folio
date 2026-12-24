import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { CorrectionsSummary, EvalRunOut, EvalRunRequest } from "../types";
import { keys } from "./keys";

/** All eval runs; polled every 3 s while one is queued or running. */
export function useEvalRuns() {
  return useQuery({
    queryKey: keys.evals,
    queryFn: () => api.get<EvalRunOut[]>("/v1/evals"),
    refetchInterval: (q) =>
      q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : false,
  });
}

export function useRunEval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: EvalRunRequest) => api.post<EvalRunOut>("/v1/evals/run", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.evals }),
  });
}

export function useCorrections() {
  return useQuery({ queryKey: keys.corrections, queryFn: () => api.get<CorrectionsSummary>("/v1/evals/corrections") });
}

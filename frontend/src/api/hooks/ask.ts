import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import type { Answer, AskRequest, SearchModesOut } from "../types";
import { keys } from "./keys";

export function useAskModes() {
  return useQuery({ queryKey: keys.askModes, queryFn: () => api.get<SearchModesOut>("/v1/ask/modes") });
}

export function useAsk() {
  return useMutation({ mutationFn: (body: AskRequest) => api.post<Answer>("/v1/ask", body) });
}

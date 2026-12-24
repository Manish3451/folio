import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import type { Analytics } from "../types";
import { keys } from "./keys";

export function useAnalytics(days: number) {
  return useQuery({ queryKey: keys.analytics(days), queryFn: () => api.get<Analytics>("/v1/analytics", { days }) });
}

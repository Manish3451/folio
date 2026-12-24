import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import type { PipelineView } from "../types";
import { keys } from "./keys";

/** The live work queue, polled every 3 s (every 15 s when only the sidebar needs it). */
export function usePipeline(intervalMs = 3000) {
  return useQuery({ queryKey: keys.pipeline, queryFn: () => api.get<PipelineView>("/v1/pipeline"), refetchInterval: intervalMs });
}

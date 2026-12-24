import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { AssignRequest, ReviewDecision, ReviewItemDetail, ReviewItemOut, ReviewPage } from "../types";
import { keys } from "./keys";

/** Open review items, optionally one reason only; cursor pages. */
export function useReviewQueue(reason: string | null) {
  return useInfiniteQuery({
    queryKey: keys.reviewList(reason),
    queryFn: ({ pageParam, signal }) =>
      api.get<ReviewPage>("/v1/review", { reason, status: "open", cursor: pageParam }, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: 20_000,
  });
}

/** Open count for the sidebar. */
export function useReviewCount() {
  return useQuery({
    queryKey: keys.reviewList("__count"),
    queryFn: () => api.get<ReviewPage>("/v1/review", { status: "open" }),
    select: (d) => d.counts.all,
    refetchInterval: 15_000,
  });
}

export function useReviewItem(id: string | undefined) {
  return useQuery({
    queryKey: keys.reviewItem(id ?? ""),
    queryFn: () => api.get<ReviewItemDetail>(`/v1/review/${id}`),
    enabled: !!id,
  });
}

export function useDecide(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ReviewDecision) => api.post<ReviewItemOut>(`/v1/review/${id}`, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.review });
      void qc.invalidateQueries({ queryKey: keys.documents });
      void qc.invalidateQueries({ queryKey: keys.cases });
      void qc.invalidateQueries({ queryKey: keys.corrections });
    },
  });
}

export function useAssign(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AssignRequest) => api.post<ReviewItemOut>(`/v1/review/${id}/assign`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.review }),
  });
}

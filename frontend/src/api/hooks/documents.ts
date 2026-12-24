import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type {
  DocumentDetail,
  DocumentPage,
  DocumentStatus,
  EventOut,
  PageDetail,
  PipelineName,
  ReviewItemOut,
  UploadAccepted,
} from "../types";
import { keys } from "./keys";

export const IN_FLIGHT: DocumentStatus[] = ["queued", "reading", "classifying", "extracting", "verifying"];
export const isInFlight = (s: DocumentStatus) => IN_FLIGHT.includes(s);

export interface DocumentFilters {
  status?: string;
  type?: string;
  q?: string;
  case_id?: string;
  days?: number;
}

/** The inbox: cursor pages, refreshed every 4 s while anything on screen is still being read. */
export function useDocuments(filters: DocumentFilters, limit = 50) {
  return useInfiniteQuery({
    queryKey: keys.documentList({ ...filters, limit }),
    queryFn: ({ pageParam, signal }) =>
      api.get<DocumentPage>("/v1/documents", { ...filters, limit, cursor: pageParam }, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: (q) => {
      const pages = q.state.data?.pages ?? [];
      const busy = pages.some((p) => p.counts.processing > 0 || p.items.some((d) => isInFlight(d.status)));
      return busy ? 4000 : false;
    },
  });
}

/** Status counts only (for the sidebar): one tiny page. */
export function useDocumentCounts() {
  return useQuery({
    queryKey: keys.documentList({ counts: true }),
    queryFn: () => api.get<DocumentPage>("/v1/documents", { limit: 1 }),
    select: (d) => d.counts,
    refetchInterval: 15_000,
  });
}

export function useDocument(id: string | undefined) {
  return useQuery({
    queryKey: keys.document(id ?? ""),
    queryFn: () => api.get<DocumentDetail>(`/v1/documents/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && isInFlight(q.state.data.status) ? 3000 : false),
  });
}

export function usePage(id: string | undefined, n: number | undefined) {
  return useQuery({
    queryKey: keys.page(id ?? "", n ?? 0),
    queryFn: () => api.get<PageDetail>(`/v1/documents/${id}/pages/${n}`),
    enabled: !!id && !!n,
    // image_url is a short-lived signed link: fetch a fresh one rather than reuse an old one for long
    staleTime: 60_000,
  });
}

export function useEvents(id: string | undefined, live: boolean) {
  return useQuery({
    queryKey: keys.events(id ?? ""),
    queryFn: () => api.get<EventOut[]>(`/v1/documents/${id}/events`),
    enabled: !!id,
    refetchInterval: live ? 2500 : false,
  });
}

export interface UploadInput {
  file: File;
  idempotencyKey: string;
  caseId?: string;
  pipeline?: PipelineName;
}

/** POST /v1/documents (or /v1/cases/{id}/documents): multipart, one file per call. */
export function useUpload() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, idempotencyKey, caseId, pipeline }: UploadInput) => {
      const form = new FormData();
      form.append("file", file);
      if (pipeline) form.append("pipeline", pipeline);
      const path = caseId ? `/v1/cases/${caseId}/documents` : "/v1/documents";
      return api.upload<UploadAccepted>(path, form, { "Idempotency-Key": idempotencyKey });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.documents });
      void qc.invalidateQueries({ queryKey: keys.pipeline });
      void qc.invalidateQueries({ queryKey: keys.cases });
    },
  });
}

export function useReprocess(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pipeline?: PipelineName) =>
      api.post<UploadAccepted>(`/v1/documents/${id}/reprocess`, pipeline ? { pipeline } : {}),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.documents });
      void qc.invalidateQueries({ queryKey: keys.pipeline });
    },
  });
}

export function useSendToReview(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (note: string) => api.post<ReviewItemOut>(`/v1/documents/${id}/review`, { note }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.document(id) });
      void qc.invalidateQueries({ queryKey: keys.review });
    },
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/v1/documents/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.documents }),
  });
}

/** Save the extraction JSON (with evidence) as a file. */
export async function downloadDocumentJson(id: string, fallbackName: string): Promise<void> {
  const { blob, filename } = await api.blob(`/v1/documents/${id}/json`);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename ?? fallbackName;
  a.click();
  URL.revokeObjectURL(url);
}

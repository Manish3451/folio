import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type {
  ApiKeyCreate,
  ApiKeyCreated,
  ApiKeyOut,
  WebhookCreate,
  WebhookCreated,
  WebhookDeliveryOut,
  WebhookOut,
  WebhookUpdate,
} from "../types";
import { keys } from "./keys";

/** Admin-only on the server, so callers pass enabled=false for other roles instead of collecting a 403. */
export function useApiKeys(enabled = true) {
  return useQuery({ queryKey: keys.apiKeys, queryFn: () => api.get<ApiKeyOut[]>("/v1/api-keys"), enabled });
}

export function useCreateApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ApiKeyCreate) => api.post<ApiKeyCreated>("/v1/api-keys", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.apiKeys }),
  });
}

export function useRevokeApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/v1/api-keys/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.apiKeys }),
  });
}

export function useWebhooks(enabled = true) {
  return useQuery({ queryKey: keys.webhooks, queryFn: () => api.get<WebhookOut[]>("/v1/webhooks"), enabled });
}

export function useCreateWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: WebhookCreate) => api.post<WebhookCreated>("/v1/webhooks", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.webhooks }),
  });
}

export function useUpdateWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: WebhookUpdate }) => api.patch<WebhookOut>(`/v1/webhooks/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.webhooks }),
  });
}

export function useDeleteWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del(`/v1/webhooks/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.webhooks }),
  });
}

export function useDeliveries(id: string | undefined) {
  return useQuery({
    queryKey: keys.deliveries(id ?? ""),
    queryFn: () => api.get<WebhookDeliveryOut[]>(`/v1/webhooks/${id}/deliveries`),
    enabled: !!id,
  });
}

export function useTestWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<WebhookDeliveryOut>(`/v1/webhooks/${id}/test`),
    onSuccess: (_d, id) => {
      void qc.invalidateQueries({ queryKey: keys.deliveries(id) });
      void qc.invalidateQueries({ queryKey: keys.webhooks });
    },
  });
}

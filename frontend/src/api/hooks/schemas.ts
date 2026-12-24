import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { SchemaCreate, SchemaOut, SchemaSummary } from "../types";
import { keys } from "./keys";

export function useSchemas() {
  return useQuery({ queryKey: keys.schemas, queryFn: () => api.get<SchemaSummary[]>("/v1/schemas") });
}

export function useSchema(docType: string | undefined, version?: number) {
  return useQuery({
    queryKey: keys.schema(docType ?? "", version),
    queryFn: () => api.get<SchemaOut>(`/v1/schemas/${docType}`, { version }),
    enabled: !!docType,
  });
}

export function useCreateSchema() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SchemaCreate) => api.post<SchemaOut>("/v1/schemas", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.schemas }),
  });
}

/** Saving makes a new version; documents read earlier keep the version they were read with. */
export function useSaveSchema(docType: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SchemaCreate) => api.put<SchemaOut>(`/v1/schemas/${docType}`, body),
    onSuccess: (data) => {
      qc.setQueryData(keys.schema(docType), data);
      void qc.invalidateQueries({ queryKey: keys.schemas });
    },
  });
}

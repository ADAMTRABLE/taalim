import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { unwrap } from "./util";

export type EntityType = "pupils" | "guardians" | "opening_balances";
export type ImportBatch = components["schemas"]["ImportBatch"];
export type ImportBatchDetail = components["schemas"]["ImportBatchDetail"];
export type ImportRow = components["schemas"]["ImportRow"];

export interface BatchSummary {
  total_rows?: number;
  valid_count?: number;
  flagged_count?: number;
  committed_count?: number;
  academic_year?: string;
  academic_year_name?: string;
  skipped_at_commit?: number;
}
export interface RowError {
  field: string;
  reason: string;
  detail?: string;
}

export const summaryOf = (b: { summary: unknown }): BatchSummary => (b.summary ?? {}) as BatchSummary;
export const rawOf = (r: ImportRow): Record<string, string> => (r.raw_data ?? {}) as Record<string, string>;
export const errorsOf = (r: ImportRow): RowError[] => (Array.isArray(r.errors) ? (r.errors as RowError[]) : []);

export function useImportBatches() {
  return useQuery({
    queryKey: ["imports", "list"],
    queryFn: () => unwrap(api.GET("/api/v1/imports/")).then((d) => (d as { results: ImportBatch[] }).results),
  });
}

export function useImportBatch(id: string | null) {
  return useQuery({
    queryKey: ["imports", "batch", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/imports/{id}/", { params: { path: { id: id! } } })),
  });
}

export function useUploadImport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { entity_type: EntityType; csv_content: string; original_filename: string; academic_year?: string }) =>
      unwrap(api.POST("/api/v1/imports/upload/", { body })),
    onSuccess: (batch) => {
      qc.setQueryData(["imports", "batch", batch.id], batch);
      qc.invalidateQueries({ queryKey: ["imports", "list"] });
    },
  });
}

export function useCommitImport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; academic_year?: string; term?: string }) =>
      unwrap(api.POST("/api/v1/imports/{id}/commit/", { params: { path: { id } }, body })),
    onSuccess: (batch) => {
      qc.setQueryData(["imports", "batch", batch.id], batch);
      // Whatever was imported changes these lists.
      for (const key of ["imports", "pupils", "guardians", "invoices", "roster"]) qc.invalidateQueries({ queryKey: [key] });
    },
  });
}

/** Downloads the column-header template. Needs the auth header, so it can't be a plain link. */
export async function downloadTemplate(entity: EntityType) {
  const { data, error } = await api.GET("/api/v1/imports/templates/{entity_type}/", {
    params: { path: { entity_type: entity } },
    parseAs: "blob",
  });
  if (error || !data) throw new Error("Could not download the template.");
  const url = URL.createObjectURL(data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${entity}_import_template.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

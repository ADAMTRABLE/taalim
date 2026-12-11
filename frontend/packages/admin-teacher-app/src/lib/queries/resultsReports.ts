import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { saveBlob } from "../download";
import { looseGet, loosePost } from "./loose";

export type ReportView = "set" | "term";
export type ReportScope = "pupil" | "stream" | "class" | "consolidated";

export interface ReportParams {
  view: ReportView; scope: ReportScope; term: string;
  pupil?: string; stream?: string; class_level?: string; set_type?: string; subject?: string; layout?: string;
}
export interface ReportTable {
  view: ReportView; scope: ReportScope; status: "FINAL" | "INTERIM" | "EXAM SET RESULT"; status_note: string; title: string; legacy: boolean;
  context: Record<string, string>;
  components: { set_type: string; name: string; weight: number | null; kind: string }[];
  pending: { name: string; state: string; label: string; subjects: string[] }[];
  /** The table as text, exactly as the PDF prints it. The browser formats nothing itself. */
  grid: { header: string[]; rows: string[][] };
  notes: string[];
  sections?: { stream: string; pupils: number; average: number | null }[];
  summary: Record<string, unknown>;
}
export interface ReportLayout { id: string; name: string; kind: string; set_types: string[]; fields_shown: Record<string, boolean>; column_order: string[]; is_active: boolean }
export interface LayoutOptions {
  fields: { key: string; label: string }[]; blocks: { key: string; label: string }[]; kinds: { key: string; label: string }[];
  set_types: { id: string; name: string; kind: string }[];
}

const query = (p: ReportParams, output?: string) =>
  "?" + Object.entries({ ...p, ...(output ? { output } : {}) }).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

/** The preview: the same table the PDF and Excel are made from. Pass null until the choices are complete. */
export const useReportPreview = (params: ReportParams | null) =>
  useQuery({ queryKey: ["results-report", params], enabled: params !== null, retry: false, queryFn: () => looseGet<ReportTable>(`/api/v1/assessments/reports/${query(params!)}`) });

export async function downloadReport(params: ReportParams, output: "pdf" | "xlsx", filename: string) {
  const { data, error } = await api.GET("/api/v1/assessments/reports/", { params: { query: { ...params, output } as never }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The report could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

export const useReportLayouts = () => useQuery({ queryKey: ["report-layouts"], queryFn: () => looseGet<ReportLayout[]>("/api/v1/assessments/report-layouts/") });
export const useLayoutOptions = () => useQuery({ queryKey: ["report-layout-options"], queryFn: () => looseGet<LayoutOptions>("/api/v1/assessments/report-layouts/options/") });

export function useSaveLayout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id?: string; body: Partial<ReportLayout> }) =>
      v.id
        ? api.PATCH("/api/v1/assessments/report-layouts/{id}/", { params: { path: { id: v.id } }, body: v.body as never }).then(({ data, error }) => { if (error) throw error; return data as unknown as ReportLayout; })
        : loosePost<ReportLayout>("/api/v1/assessments/report-layouts/", v.body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["report-layouts"] }),
  });
}
export function useCreateStarterLayouts() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => loosePost<ReportLayout[]>("/api/v1/assessments/report-layouts/starters/", {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["report-layouts"] }) });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { saveBlob } from "../download";
import { looseDelete, looseGet, loosePost, loosePut } from "./loose";

export interface ReportLayout {
  id: string; name: string; kind: string; kind_label: string; description: string; components: string[]; fields: string[]; is_active: boolean;
}
export type LayoutInput = Pick<ReportLayout, "name" | "kind" | "description" | "components" | "fields" | "is_active">;
export interface ReportOptions {
  set_types: { id: string; name: string; kind: string }[];
  fields: { key: string; label: string }[];
  reports: { key: string; label: string }[];
  kinds: { key: string; label: string }[];
}
export interface ReportTable { title: string | null; headers: string[]; rows: string[][]; right: number[] }
export interface ReportBlock { kind: string; heading: string; info: [string, string][]; tables: ReportTable[]; summary: [string, string][]; comments: [string, string][] }
export interface ReportData {
  meta: { title: string; status: "final" | "interim" | "exam_set"; status_label: string; notes: string[]; landscape: boolean; term: string; year: string; layout: { id: string | null; name: string; fields: string[] } };
  blocks: ReportBlock[];
}
export interface ReportParams { term: string; report: string; stream?: string; classLevel?: string; pupil?: string; setType?: string; subject?: string; layout?: string }

const LAYOUTS = ["report-layouts"];
const BASE = "/api/v1/assessments";

export function reportQuery(p: ReportParams, fmt?: "pdf" | "xlsx"): string {
  const q = new URLSearchParams({ term: p.term, report: p.report });
  if (p.stream) q.set("stream", p.stream);
  if (p.classLevel) q.set("class_level", p.classLevel);
  if (p.pupil) q.set("pupil", p.pupil);
  if (p.setType) q.set("set_type", p.setType);
  if (p.subject) q.set("subject", p.subject);
  if (p.layout) q.set("layout", p.layout);
  if (fmt) q.set("fmt", fmt);
  return q.toString();
}

export const useReportOptions = () => useQuery({ queryKey: ["exam-report-options"], queryFn: () => looseGet<ReportOptions>(`${BASE}/exam-reports/options/`) });
export const useReportLayouts = () => useQuery({ queryKey: LAYOUTS, queryFn: () => looseGet<ReportLayout[]>(`${BASE}/report-layouts/`) });

export function useReportPreview(query: string) {
  return useQuery({ queryKey: ["exam-report-preview", query], enabled: Boolean(query), retry: false, queryFn: () => looseGet<ReportData>(`${BASE}/exam-reports/preview/?${query}`) });
}

export function useSaveLayout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: LayoutInput & { id?: string }) => (id ? loosePut<ReportLayout>(`${BASE}/report-layouts/${id}/`, body) : loosePost<ReportLayout>(`${BASE}/report-layouts/`, body)),
    onSuccess: () => qc.invalidateQueries({ queryKey: LAYOUTS }),
  });
}
export function useDeactivateLayout() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: string) => looseDelete<void>(`${BASE}/report-layouts/${id}/`), onSuccess: () => qc.invalidateQueries({ queryKey: LAYOUTS }) });
}
export function useSeedStarters() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => loosePost<ReportLayout[]>(`${BASE}/report-layouts/seed-starters/`), onSuccess: () => qc.invalidateQueries({ queryKey: LAYOUTS }) });
}

/** Fetches the PDF or Excel file with the signed-in session and saves it. Throws the server's message on failure. */
export async function downloadExamReport(p: ReportParams, fmt: "pdf" | "xlsx") {
  const client = api as unknown as { GET: (path: string, init?: unknown) => Promise<{ data?: unknown; error?: unknown }> };
  const { data, error } = await client.GET(`${BASE}/exam-reports/export/?${reportQuery(p, fmt)}`, { parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The report could not be created.");
  saveBlob(data as Blob, `results-report.${fmt}`);
}

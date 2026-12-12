import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { unwrap } from "./util";

export type AssessmentType = components["schemas"]["AssessmentType"];
export type ExamSession = components["schemas"]["ExamSession"];
export type SessionStatus = ExamSession["status"];

export interface ModerationItem {
  assessment: string; name: string; subject: string; pupils: number; entered: number; absent: number; excused: number; missing: number;
  mean_percent: number | null; median_percent: number | null; lowest_percent: number | null; highest_percent: number | null;
  outliers: { pupil: string; admission_number: string; score: number; percent: number; note: string }[]; flags: string[];
}
export interface ImportRow { row: number; admission_number: string; pupil_name: string; class_name?: string; stream_name?: string; uploaded_class?: string; uploaded_stream?: string; mark: string; action: string; error: string }
export interface ImportResult { applied: boolean; rows: ImportRow[]; summary: Record<"new" | "change" | "unchanged" | "skip" | "error", number> }
export interface HistoryRow { id: string; pupil_name: string; old_score: string | null; old_status: string; new_score: string | null; new_status: string; reason: string; changed_by_name: string; changed_at: string }

const asList = <T,>(d: unknown) => (Array.isArray(d) ? d : (d as { results: T[] }).results) as T[];

export function useAssessmentTypes() {
  return useQuery({ queryKey: ["assessment-types"], queryFn: async () => asList<AssessmentType>(await unwrap(api.GET("/api/v1/assessments/types/"))) });
}
export function useSaveType() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id?: string; name?: string; category?: "continuous" | "exam"; is_active?: boolean }) =>
      v.id ? unwrap(api.PATCH("/api/v1/assessments/types/{id}/", { params: { path: { id: v.id } }, body: v }))
           : unwrap(api.POST("/api/v1/assessments/types/", { body: { name: v.name!, category: v.category!, is_active: true } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["assessment-types"] }),
  });
}

export function useSessions(term: string | undefined) {
  return useQuery({
    queryKey: ["exam-sessions", term], enabled: Boolean(term),
    queryFn: async () => asList<ExamSession>(await unwrap(api.GET("/api/v1/assessments/sessions/", { params: { query: { term } } }))),
  });
}
export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { term: string; name: string; set_type?: string | null }) => unwrap(api.POST("/api/v1/assessments/sessions/", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["exam-sessions"] }),
  });
}
export function useAdvanceSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; to: SessionStatus; reason?: string; allow_incomplete?: boolean }) =>
      unwrap(api.POST("/api/v1/assessments/sessions/{id}/advance/", { params: { path: { id: v.id } }, body: { to: v.to, reason: v.reason ?? "", allow_incomplete: v.allow_incomplete ?? false } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["exam-sessions"] }); qc.invalidateQueries({ queryKey: ["assessments"] }); },
  });
}
export function useSessionModeration(id: string | null) {
  return useQuery({
    queryKey: ["session-moderation", id], enabled: Boolean(id),
    queryFn: () => unwrap(api.GET("/api/v1/assessments/sessions/{id}/moderation/", { params: { path: { id: id! } } })) as unknown as Promise<{ name: string; status: string; assessments: ModerationItem[]; flagged: number }>,
  });
}
export function useAssessmentHistory(id: string | null) {
  return useQuery({
    queryKey: ["assessment-history", id], enabled: Boolean(id),
    queryFn: () => unwrap(api.GET("/api/v1/assessments/{id}/history/", { params: { path: { id: id! } } })) as unknown as Promise<HistoryRow[]>,
  });
}

export async function downloadMarksTemplate(assessmentId: string, name: string) {
  const { data, error } = await api.GET("/api/v1/assessments/{id}/marks-template/", { params: { path: { id: assessmentId } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The template could not be created.");
  saveBlob(data as unknown as Blob, `${name.replace(/[^\w-]+/g, "-")}-marks.xlsx`);
}

export function useImportMarks(assessmentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { file: File; confirm: boolean; reason?: string }) => {
      const r = await unwrap(api.POST("/api/v1/assessments/{id}/import-marks/", {
        params: { path: { id: assessmentId } }, body: { file: v.file } as never,
        bodySerializer: (() => { const fd = new FormData(); fd.append("file", v.file); fd.append("confirm", String(v.confirm)); if (v.reason) fd.append("reason", v.reason); return fd; }) as never,
      }));
      return r as unknown as ImportResult;
    },
    onSuccess: (r) => { if (r.applied) { qc.invalidateQueries({ queryKey: ["assessment-scores", assessmentId] }); qc.invalidateQueries({ queryKey: ["term-results"] }); } },
  });
}

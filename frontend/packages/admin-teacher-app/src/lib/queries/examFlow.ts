import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { looseGet, loosePost } from "./loose";

export interface SetupStatus {
  components: { done: boolean; has_continuous: boolean; exam_sets: { id: string; name: string; kind: "exam" | "continuous" }[] };
  scheme: { done: boolean; legacy_weights: boolean; levels: { class_level: string; name: string; scheme: string | null; counts_continuous: boolean }[] };
  grading: { done: boolean; levels: { class_level: string; name: string; scale: string | null; scope: "level" | "default" | "none" }[]; presets: { key: string; label: string }[] };
}
export interface SheetRow { assessment: string; name: string; subject: string; class_level: string; stream: string; pupils: number; marked: number; missing: number; submitted: boolean }
export interface Readiness { session: string; papers: number; submitted: number; waiting: SheetRow[]; all_submitted: boolean }

const STATUS = ["assessment-setup-status"];

export const useSetupStatus = () => useQuery({ queryKey: STATUS, queryFn: () => looseGet<SetupStatus>("/api/v1/assessments/setup-status/") });

export const useReadiness = (sessionId: string | null) =>
  useQuery({ queryKey: ["session-readiness", sessionId], enabled: Boolean(sessionId), queryFn: () => looseGet<Readiness>(`/api/v1/assessments/sessions/${sessionId}/readiness/`) });

function useFlowMutation<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => ["exam-sessions", "assessments", "session-readiness", "session-moderation", STATUS[0]].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
}

export const useGeneratePapers = () =>
  useFlowMutation((v: { id: string; class_levels: string[]; max_score: number }) =>
    loosePost<{ created: number; skipped: number; levels_without_subjects: string[] }>(`/api/v1/assessments/sessions/${v.id}/generate-papers/`, { class_levels: v.class_levels, max_score: v.max_score }));
export const useSubmitSheet = () => useFlowMutation((v: { id: string; reason?: string }) => loosePost<unknown>(`/api/v1/assessments/${v.id}/submit/`, { reason: v.reason ?? "" }));
export const useUnsubmitSheet = () => useFlowMutation((v: { id: string; reason?: string }) => loosePost<unknown>(`/api/v1/assessments/${v.id}/unsubmit/`, { reason: v.reason ?? "" }));
export const useApplyGradingPreset = () =>
  useFlowMutation((v: { preset: string; class_levels: string[]; replace: boolean }) => loosePost<{ applied_to: string[]; kept_existing: string[] }>("/api/v1/assessments/grading-presets/", v));

export interface ScopeRow { term: string; subject: string; subject_name: string; class_level: string; stream: string | null; label: string; basis: "own" | "on_behalf" }
export interface MyScope { restricted: boolean; rows: ScopeRow[] }
/** Which classes and subjects this person may enter marks for. A subject teacher: their own. A class teacher: also the rest of their class (on behalf). */
export const useMyScope = (term: string) =>
  useQuery({ queryKey: ["assessment-my-scope", term], enabled: Boolean(term), queryFn: () => looseGet<MyScope>(`/api/v1/assessments/my-scope/?term=${term}`) });

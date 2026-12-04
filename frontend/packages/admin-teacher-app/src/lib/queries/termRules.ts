import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";

export interface PeriodRow { id: string; class_level: string | null; number: number; label: string; start_time: string; end_time: string; is_break: boolean }
export interface RemarkRow {
  id: string; assessment: string; assessment_name: string; subject: string; term: string; pupil: string; pupil_name: string;
  old_score: string | null; new_score: string; reason: string; status: "requested" | "approved" | "rejected";
  requested_by: string; decided_by: string; decision_note: string; created_at: string;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
const A = api as any;
const get = (path: string, query?: Record<string, string>) => unwrap(A.GET(path, { params: { query } }));
const send = (m: "POST" | "PATCH" | "DELETE", path: string, body?: unknown, id?: string) => unwrap(A[m](path, { params: { path: id ? { id } : undefined }, body }));

export const usePeriods = () => useQuery({ queryKey: ["periods"], refetchOnMount: "always", queryFn: () => get("/api/v1/timetable/periods/").then((d: any) => (d.results ?? d) as PeriodRow[]) });
export function useSavePeriod() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: Partial<PeriodRow> & { id?: string }) => (v.id ? send("PATCH", "/api/v1/timetable/periods/{id}/", v, v.id) : send("POST", "/api/v1/timetable/periods/", v)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["periods"] }),
  });
}
export function useDeletePeriod() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: string) => send("DELETE", "/api/v1/timetable/periods/{id}/", undefined, id), onSuccess: () => qc.invalidateQueries({ queryKey: ["periods"] }) });
}

export function useTermAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; action: "close" | "reopen" | "set-current"; reason?: string }) =>
      send("POST", `/api/v1/academics/terms/{id}/${v.action}/`, v.action === "reopen" ? { reason: v.reason } : undefined, v.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["terms"] }),
  });
}

export const useRemarkRequests = () => useQuery({ queryKey: ["remark-requests"], refetchOnMount: "always", queryFn: () => get("/api/v1/assessments/remark-requests/") as Promise<RemarkRow[]> });
export function useRequestRemark() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { assessment: string; pupil: string; new_score: string; reason: string }) => send("POST", "/api/v1/assessments/remark-requests/", v),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["remark-requests"] }),
  });
}
export function useDecideRemark() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; approve: boolean; note?: string }) => send("POST", "/api/v1/assessments/remark-requests/{id}/decide/", { approve: v.approve, note: v.note ?? "" }, v.id),
    onSuccess: () => Promise.all([qc.invalidateQueries({ queryKey: ["remark-requests"] }), qc.invalidateQueries({ queryKey: ["assessment-scores"] })]),
  });
}

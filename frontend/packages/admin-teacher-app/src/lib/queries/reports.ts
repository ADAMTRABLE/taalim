import { useQuery, useQueries } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { unwrap } from "./util";

export type ReportRows = Record<string, unknown>[];
export interface ReportScope { stream?: string; classLevel?: string }

const scopeQuery = (s: ReportScope) => ({ stream: s.stream, class_level: s.classLevel });

/** Today's register across the school (or a class). */
export function useDailyAttendance(date: string, scope: ReportScope = {}, enabled = true) {
  return useQuery({
    queryKey: ["report", "attendance-daily", date, scope], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/reports/attendance/daily/", { params: { query: { date, ...scopeQuery(scope) } } })),
  });
}

export function useFeeCollection(term: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["report", "fee-collection", term], enabled: enabled && Boolean(term),
    queryFn: () => unwrap(api.GET("/api/v1/reports/finance/collection-summary/", { params: { query: { term: term! } } })),
  });
}

export function useOutstanding(term: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["report", "outstanding", term], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/reports/finance/outstanding/", { params: { query: { term } } })),
  });
}

export function usePaymentMethods(term: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["report", "payment-methods", term], enabled: enabled && Boolean(term),
    queryFn: () => unwrap(api.GET("/api/v1/reports/finance/payment-methods/", { params: { query: { term: term! } } })),
  });
}

export function usePupilRegister(enabled = true) {
  return useQuery({
    queryKey: ["report", "pupil-register"], enabled,
    queryFn: () => unwrap(api.GET("/api/v1/reports/admin/pupil-register/", { params: { query: {} } })),
  });
}

type SubjectPerformance = components["schemas"]["SubjectPerformance"];

/** One call per subject — the API reports one subject at a time. */
export function useSubjectPerformances(term: string | undefined, subjects: { id: string; name: string }[], enabled = true) {
  return useQueries({
    queries: subjects.map((s) => ({
      queryKey: ["report", "subject-performance", term, s.id],
      enabled: enabled && Boolean(term),
      queryFn: () => unwrap(api.GET("/api/v1/reports/academic/subject-performance/", { params: { query: { term: term!, subject: s.id } } })) as Promise<SubjectPerformance>,
    })),
  });
}

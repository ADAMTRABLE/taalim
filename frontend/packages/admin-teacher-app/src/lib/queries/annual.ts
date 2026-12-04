import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";

export interface Policy {
  annual_method: "average" | "weighted" | "total" | "none";
  term_weights: Record<string, number>;
  promotion_min_average: string;
  promotion_subject_min: string;
  promotion_required_subjects: string[];
}
export interface AnnualPupil {
  pupil: string; name: string; admission_number: string;
  subjects: { subject: string; terms: number; final_score: number; average: number; grade: string }[];
  overall_average: number | null; position: number | null;
  suggestion: "promote" | "review" | "no_results"; reasons: string[]; decision: string | null; decision_reason: string;
}
export interface AnnualOverview { method: string; terms_in_year: number; pupils: AnnualPupil[] }

export function usePolicy() {
  return useQuery({ queryKey: ["result-policy"], queryFn: () => unwrap(api.GET("/api/v1/assessments/policy/")) as unknown as Promise<Policy> });
}
export function useSavePolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<Policy>) => unwrap(api.PATCH("/api/v1/assessments/policy/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["result-policy"] }),
  });
}
export function useAnnual(year: string, level: string) {
  return useQuery({
    queryKey: ["annual", year, level], enabled: Boolean(year && level),
    queryFn: () => unwrap(api.GET("/api/v1/assessments/annual/", { params: { query: { academic_year: year, class_level: level } } })) as unknown as Promise<AnnualOverview>,
  });
}
export function useComputeAnnual() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { year: string; level: string }) => unwrap(api.POST("/api/v1/assessments/annual/compute/", { body: { academic_year: v.year, class_level: v.level } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["annual"] }),
  });
}
export function useDecide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { pupil: string; year: string; decision: "promote" | "repeat" | "conditional"; reason: string }) =>
      unwrap(api.POST("/api/v1/assessments/annual/decision/", { body: { pupil: v.pupil, academic_year: v.year, decision: v.decision, reason: v.reason } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["annual"] }),
  });
}

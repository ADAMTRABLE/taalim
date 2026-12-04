import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { looseDelete, looseGet, loosePatch, loosePost, loosePut } from "./loose";

export interface ExamSetType { id: string; name: string; kind: "exam" | "continuous"; sequence: number; is_active: boolean }
export interface SchemeComponent { set_type: string; set_type_name?: string; weight_percent: string | number; included: boolean }
export interface ResultScheme {
  id: string; name: string; class_level: string | null; class_level_name: string; effective_from: string | null;
  method: "weighted" | "average" | "best_n"; best_n: number | null; missing_rule: "rescale" | "zero"; is_active: boolean; components: SchemeComponent[];
}
export type SchemeInput = Omit<ResultScheme, "id" | "class_level_name" | "components"> & { components: SchemeComponent[] };
export interface Policy {
  annual_method: string; term_weights: Record<string, number>; promotion_basis: string; promotion_set_type: string | null;
  promotion_min_average: string; promotion_subject_min: string; promotion_required_subjects: string[];
}

const SETS = ["exam-set-types"], SCHEMES = ["result-schemes"], POLICY = ["result-policy"], STATUS = ["assessment-setup-status"];

export const useExamSetTypes = () => useQuery({ queryKey: SETS, queryFn: () => looseGet<ExamSetType[]>("/api/v1/assessments/set-types/") });
export const useSchemes = () => useQuery({ queryKey: SCHEMES, queryFn: () => looseGet<ResultScheme[]>("/api/v1/assessments/schemes/") });
export const usePolicy = () => useQuery({ queryKey: POLICY, queryFn: () => looseGet<Policy>("/api/v1/assessments/policy/") });

function useInvalidating<V, R>(fn: (v: V) => Promise<R>, keys: string[][]) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => keys.forEach((k) => qc.invalidateQueries({ queryKey: k })) });
}
export const useAddSetType = () => useInvalidating((b: { name: string; sequence: number; kind?: "exam" | "continuous" }) => loosePost<ExamSetType>("/api/v1/assessments/set-types/", b), [SETS, STATUS]);
export const useUpdateSetType = () => useInvalidating(({ id, ...b }: Partial<ExamSetType> & { id: string }) => loosePatch<ExamSetType>(`/api/v1/assessments/set-types/${id}/`, b), [SETS]);
export const useDeleteSetType = () => useInvalidating((id: string) => looseDelete<void>(`/api/v1/assessments/set-types/${id}/`), [SETS]);
export const useSaveScheme = () => useInvalidating(({ id, ...b }: SchemeInput & { id?: string }) => id ? loosePut<ResultScheme>(`/api/v1/assessments/schemes/${id}/`, b) : loosePost<ResultScheme>("/api/v1/assessments/schemes/", b), [SCHEMES, STATUS]);
export const useDeleteScheme = () => useInvalidating((id: string) => looseDelete<void>(`/api/v1/assessments/schemes/${id}/`), [SCHEMES]);
export const useSavePolicy = () => useInvalidating((b: Partial<Policy>) => loosePatch<Policy>("/api/v1/assessments/policy/", b), [POLICY]);

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";

export interface RemarkRow {
  pupil: string; name: string; admission_number: string; average: number | null;
  class_teacher_comment: string; head_teacher_comment: string; conduct: string; published: boolean;
}
export interface Phrase { id: string; role: "class_teacher" | "head_teacher"; min_average: number; max_average: number; text: string }
export const CONDUCT = [
  { value: "excellent", label: "Excellent" }, { value: "very_good", label: "Very good" }, { value: "good", label: "Good" },
  { value: "fair", label: "Fair" }, { value: "needs_improvement", label: "Needs improvement" },
];

export function useRemarks(term: string, stream?: string, classLevel?: string) {
  return useQuery({
    queryKey: ["remarks", term, stream, classLevel], enabled: Boolean(term && (stream || classLevel)),
    queryFn: () => unwrap(api.GET("/api/v1/assessments/remarks/", { params: { query: { term, ...(stream ? { stream } : { class_level: classLevel }) } } })) as unknown as Promise<{ next_term_begins: string | null; pupils: RemarkRow[] }>,
  });
}
export function useSaveRemark(term: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { pupil: string; class_teacher_comment?: string; head_teacher_comment?: string; conduct?: string }) =>
      unwrap(api.PUT("/api/v1/assessments/remarks/", { body: { term, ...v } as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["remarks", term] }),
  });
}
export function usePhrases() {
  return useQuery({
    queryKey: ["phrases"],
    queryFn: async () => { const d = (await unwrap(api.GET("/api/v1/assessments/phrases/"))) as unknown; return (Array.isArray(d) ? d : (d as { results: Phrase[] }).results) as Phrase[]; },
  });
}
export function useSetNextTerm() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { term: string; date: string | null }) => unwrap(api.PATCH("/api/v1/academics/terms/{id}/", { params: { path: { id: v.term } }, body: { next_term_begins: v.date } as never })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["remarks"] }); qc.invalidateQueries({ queryKey: ["terms"] }); },
  });
}

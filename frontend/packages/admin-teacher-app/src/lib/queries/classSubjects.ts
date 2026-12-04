import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { looseGet, loosePost } from "./loose";
import type { BulkBody, Preview, Status } from "../subjectAssignment";

export interface ClassSubjectSummary {
  academic_year: { id: string; name: string; status: string; is_current: boolean };
  subjects: { id: string; name: string; code: string; is_thematic_group: boolean }[];
  class_levels: { id: string; name: string; assigned: number; status: Status; subjects: string[] }[];
  assignments: [string, string][];
  totals: { subjects: number; class_levels: number; assignments: number };
  unassigned_subjects: { id: string; name: string }[];
  classes_without_subjects: string[];
}
export type BulkResult = Preview & { academic_year: string; dry_run: boolean; pairs?: number; created?: number; removed?: number };

const KEY = "class-subject-summary";

/** Which subjects each class takes in a year: everything the Subjects per class screen and paper generation need. */
export const useClassSubjectSummary = (year: string) =>
  useQuery({ queryKey: [KEY, year], enabled: Boolean(year), queryFn: () => looseGet<ClassSubjectSummary>(`/api/v1/academics/class-subjects/summary/?academic_year=${year}`) });

function useBulk(path: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: BulkBody) => loosePost<BulkResult>(`/api/v1/academics/class-subjects/${path}/`, body),
    onSuccess: (_r, body) => {
      if (body.dry_run) return; // a preview changes nothing
      ["class-subject-summary", "assessment-setup-status"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    },
  });
}
export const useBulkAssign = () => useBulk("bulk-assign");
export const useBulkRemove = () => useBulk("bulk-remove");

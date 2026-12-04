import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";
import { useStaffList } from "./staff";

export interface MatrixCell { assignment_id?: string; staff_id?: string; staff_name?: string; applicable?: boolean }
export interface MatrixRow { stream_id: string | null; class_level_id: string | null; label: string; cells: Record<string, MatrixCell | null>; gaps: number; class_teacher: string | null }
export interface Matrix { term: string; subjects: { id: string; name: string }[]; rows: MatrixRow[]; total_gaps: number; classes_without_class_teacher: number }
export interface LoadAssignment { id: string; subject: string; subject_id: string; class_label: string; stream_id: string | null; class_level_id: string | null; is_class_teacher: boolean; pupils: number }
export interface Workload { staff_id: string; staff_name: string; staff_number: string; assignments: LoadAssignment[]; classes: number; subjects: number; pupils: number; periods_per_week: number; class_teacher_of: string[] }
export interface MyClasses extends Omit<Workload, "staff_id" | "staff_name" | "staff_number"> { term: string; term_name: string; staff_id: string | null; staff_name?: string }
export interface NewAssignment { staff: string; subject: string; term: string; stream?: string; class_level?: string; is_class_teacher: boolean }

const KEY = ["teaching"];

export function useMatrix(term: string) {
  return useQuery({ queryKey: [...KEY, "matrix", term], enabled: Boolean(term),
    queryFn: () => unwrap(api.GET("/api/v1/staff/teacher-assignments/matrix/", { params: { query: { term } } })) as unknown as Promise<Matrix> });
}
export function useWorkload(term: string) {
  return useQuery({ queryKey: [...KEY, "workload", term], enabled: Boolean(term),
    queryFn: () => unwrap(api.GET("/api/v1/staff/teacher-assignments/workload/", { params: { query: { term } } })) as unknown as Promise<Workload[]> });
}
export function useMyClasses() {
  return useQuery({ queryKey: [...KEY, "mine"],
    queryFn: () => unwrap(api.GET("/api/v1/staff/teacher-assignments/mine/", { params: { query: {} } })) as unknown as Promise<MyClasses> });
}
export function useTeachers() {
  const staff = useStaffList();
  return { ...staff, data: (staff.data ?? []).filter((s) => ["teacher", "class_teacher", "head_teacher", "deputy_head_teacher"].includes(s.role) && s.employment_status === "active") };
}
function useInvalidate() { const qc = useQueryClient(); return () => qc.invalidateQueries({ queryKey: KEY }); }
export function useAssign() {
  const inv = useInvalidate();
  return useMutation({ mutationFn: (body: NewAssignment) => unwrap(api.POST("/api/v1/staff/teacher-assignments/", { body: body as never })), onSuccess: inv });
}
export function useUnassign() {
  const inv = useInvalidate();
  return useMutation({ mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/staff/teacher-assignments/{id}/", { params: { path: { id } } })), onSuccess: inv });
}
export function useToggleClassTeacher() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (v: { id: string; is_class_teacher: boolean }) =>
      unwrap(api.PATCH("/api/v1/staff/teacher-assignments/{id}/", { params: { path: { id: v.id } }, body: { is_class_teacher: v.is_class_teacher } as never })),
    onSuccess: inv });
}
export function useCopyAssignments() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (v: { from_term: string; to_term: string }) => unwrap(api.POST("/api/v1/staff/teacher-assignments/copy/", { body: v })) as unknown as Promise<{ copied: number; skipped: string[] }>,
    onSuccess: inv });
}

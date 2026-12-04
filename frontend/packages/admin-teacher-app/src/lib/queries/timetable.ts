import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type TimetableSlot = components["schemas"]["TimetableSlot"];
type TimetableSlotRequest = components["schemas"]["TimetableSlotRequest"];
type TeacherAssignment = components["schemas"]["TeacherAssignment"];

export function useTimetable(scope: { term?: string; stream?: string }) {
  return useQuery({
    queryKey: ["timetable", scope],
    enabled: Boolean(scope.term && scope.stream),
    queryFn: () =>
      fetchAllPages<TimetableSlot>((cursor) =>
        unwrap(
          api.GET("/api/v1/timetable/", { params: { query: { term: scope.term, stream: scope.stream, cursor } } }),
        ) as Promise<{ results: TimetableSlot[]; next?: string | null }>,
      ),
  });
}

/** Whole-term slots across all streams — used client-side to grey out teacher-busy cells before the server rejects them. */
export function useTermTimetable(term?: string) {
  return useQuery({
    queryKey: ["timetable", { term }],
    enabled: Boolean(term),
    queryFn: () =>
      fetchAllPages<TimetableSlot>((cursor) =>
        unwrap(api.GET("/api/v1/timetable/", { params: { query: { term, cursor } } })) as Promise<{
          results: TimetableSlot[];
          next?: string | null;
        }>,
      ),
  });
}

export function useCreateSlot() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TimetableSlotRequest) => unwrap(api.POST("/api/v1/timetable/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["timetable"] }),
  });
}

export function useDeleteSlot() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.DELETE("/api/v1/timetable/{id}/", { params: { path: { id } } }) as never),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["timetable"] }),
  });
}

export function useTeacherAssignments(term?: string) {
  return useQuery({
    queryKey: ["teacher-assignments", term],
    enabled: Boolean(term),
    queryFn: () =>
      fetchAllPages<TeacherAssignment>((cursor) =>
        unwrap(
          api.GET("/api/v1/staff/teacher-assignments/", { params: { query: { term, cursor } } }),
        ) as Promise<{ results: TeacherAssignment[]; next?: string | null }>,
      ),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";

type AcademicYear = components["schemas"]["AcademicYear"];
type Term = components["schemas"]["Term"];
type ClassLevel = components["schemas"]["ClassLevel"];
type Subject = components["schemas"]["Subject"];
type Stream = components["schemas"]["Stream"];

async function unwrap<T>(promise: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await promise;
  if (error) throw error;
  return data as T;
}

// --- Academic Years --------------------------------------------------

export function useAcademicYears() {
  return useQuery({
    queryKey: ["academic-years"],
    queryFn: () => unwrap(api.GET("/api/v1/academics/academic-years/")).then((d) => (d as { results: AcademicYear[] }).results),
  });
}

export function useCreateAcademicYear() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; start_date: string; end_date: string }) =>
      unwrap(api.POST("/api/v1/academics/academic-years/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["academic-years"] }),
  });
}

export function useSetCurrentAcademicYear() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST("/api/v1/academics/academic-years/{id}/set-current/", { params: { path: { id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["academic-years"] }),
  });
}

// --- Terms -------------------------------------------------------------

export function useTerms() {
  return useQuery({
    queryKey: ["terms"],
    queryFn: () => unwrap(api.GET("/api/v1/academics/terms/")).then((d) => (d as { results: Term[] }).results),
  });
}

export function useCreateTerm() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { academic_year: string; name: string; sequence: number; start_date: string; end_date: string }) =>
      unwrap(api.POST("/api/v1/academics/terms/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["terms"] }),
  });
}

// --- Class Levels --------------------------------------------------------

export function useClassLevels() {
  return useQuery({
    queryKey: ["class-levels"],
    queryFn: () => unwrap(api.GET("/api/v1/academics/class-levels/")).then((d) => (d as { results: ClassLevel[] }).results),
  });
}

export function useCreateClassLevel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; sequence: number; capacity?: number | null }) =>
      unwrap(api.POST("/api/v1/academics/class-levels/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["class-levels"] }),
  });
}

// --- Subjects --------------------------------------------------------

export function useSubjects() {
  return useQuery({
    queryKey: ["subjects"],
    queryFn: () => unwrap(api.GET("/api/v1/academics/subjects/")).then((d) => (d as { results: Subject[] }).results),
  });
}

export function useCreateSubject() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; code?: string; is_thematic_group?: boolean }) =>
      unwrap(api.POST("/api/v1/academics/subjects/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["subjects"] }),
  });
}

// --- Streams -------------------------------------------------------------

export function useStreams() {
  return useQuery({
    queryKey: ["streams"],
    queryFn: () => unwrap(api.GET("/api/v1/academics/streams/")).then((d) => (d as { results: Stream[] }).results),
  });
}

export function useCreateStream() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { class_level: string; academic_year: string; name: string; capacity?: number | null }) =>
      unwrap(api.POST("/api/v1/academics/streams/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["streams"] }),
  });
}

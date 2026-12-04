import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { fetchAllPages, unwrap } from "./util";

export type Application = components["schemas"]["AdmissionApplication"];
export interface Lookalike { kind: string; name: string; ref: string; why: string }

export function useApplications(status: string) {
  return useQuery({
    queryKey: ["applications", status],
    queryFn: () =>
      fetchAllPages<Application>((cursor) =>
        unwrap(api.GET("/api/v1/pupils/admissions/", { params: { query: { status: (status || undefined) as never, cursor } as never } })) as Promise<{ results: Application[]; next?: string | null }>,
      ),
  });
}

/** The look-alike list the server attaches to a refused save, if any. */
export function lookalikes(err: unknown): Lookalike[] {
  const d = (err as { duplicates?: Lookalike[] } | null)?.duplicates;
  return Array.isArray(d) ? d : [];
}

export function useCreateApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => unwrap(api.POST("/api/v1/pupils/admissions/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["applications"] }),
  });
}

export function useMoveApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; to: string; reason?: string }) =>
      unwrap(api.POST("/api/v1/pupils/admissions/{id}/move/", { params: { path: { id: v.id } }, body: { to: v.to as never, reason: v.reason ?? "" } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["applications"] }),
  });
}

export function useAdmitApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; body: Record<string, unknown> }) =>
      unwrap(api.POST("/api/v1/pupils/admissions/{id}/admit/", { params: { path: { id: v.id } }, body: v.body as never })),
    onSuccess: () => Promise.all([qc.invalidateQueries({ queryKey: ["applications"] }), qc.invalidateQueries({ queryKey: ["pupils"] })]),
  });
}

export async function nextAdmissionNumber(yearId: string): Promise<string> {
  const d = await unwrap(api.GET("/api/v1/pupils/next-admission-number/", { params: { query: { academic_year: yearId } } }));
  return (d as { admission_number: string }).admission_number;
}

export async function downloadLetter(id: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/pupils/admissions/{id}/letter/", { params: { path: { id } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The letter could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

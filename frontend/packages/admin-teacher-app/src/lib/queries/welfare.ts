import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type Page<T> = { results: T[]; next?: string | null };
const all = <T,>(fetchPage: (cursor?: string) => Promise<unknown>) => fetchAllPages<T>(fetchPage as (c?: string) => Promise<Page<T>>);

export type DisciplineRecord = components["schemas"]["DisciplineRecord"];
export type MedicalRecord = components["schemas"]["MedicalRecord"];
export type Document = components["schemas"]["Document"];

export function useDiscipline() {
  return useQuery({
    queryKey: ["welfare", "discipline"],
    queryFn: () => all<DisciplineRecord>((cursor) => unwrap(api.GET("/api/v1/welfare/discipline/", { params: { query: { cursor } } }))),
  });
}
export function useRecordIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { pupil: string; incident_date: string; description: string; action_taken: string }) =>
      unwrap(api.POST("/api/v1/welfare/discipline/record-incident/", { body: b })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["welfare", "discipline"] }),
  });
}

export function useMedicalRecords() {
  return useQuery({
    queryKey: ["welfare", "medical"],
    queryFn: () => all<MedicalRecord>((cursor) => unwrap(api.GET("/api/v1/welfare/medical/", { params: { query: { cursor } } }))),
  });
}
export function useSaveMedical() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { pupil: string; condition_notes: string; allergies: string; emergency_contact_name: string; emergency_contact_phone: string }) =>
      unwrap(api.POST("/api/v1/welfare/medical/upsert/", { body: b })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["welfare", "medical"] }),
  });
}
export function useGrantMedicalAccess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { record: string; staff: string }) =>
      unwrap(api.POST("/api/v1/welfare/medical/{id}/grant-access/", { params: { path: { id: b.record } }, body: { staff: b.staff } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["welfare", "medical"] }),
  });
}
export function useRevokeMedicalAccess() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (b: { record: string; staff: string }) => {
      const { error } = await api.POST("/api/v1/welfare/medical/{id}/revoke-access/", { params: { path: { id: b.record } }, body: { staff: b.staff } });
      if (error) throw error;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["welfare", "medical"] }),
  });
}

// ---- documents ----
export function useDocuments(ownerType: string) {
  return useQuery({
    queryKey: ["documents", ownerType],
    queryFn: () => all<Document>((cursor) => unwrap(api.GET("/api/v1/documents/", { params: { query: { cursor, owner_type: ownerType || undefined } as never } }))),
  });
}
export function useAddDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { owner_type: "pupil" | "staff" | "school"; owner_id: string; document_type: Document["document_type"]; file_url: string }) =>
      unwrap(api.POST("/api/v1/documents/", { body: b as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });
}
export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { const { error } = await api.DELETE("/api/v1/documents/{id}/", { params: { path: { id } } }); if (error) throw error; },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { fetchAllPages, unwrap } from "./util";

export type Bursary = components["schemas"]["Bursary"];
export type BursaryInput = components["schemas"]["BursaryRequest"];

export function useBursaries(status: string) {
  return useQuery({
    queryKey: ["bursaries", status],
    queryFn: () =>
      fetchAllPages<Bursary>((cursor) =>
        unwrap(api.GET("/api/v1/fees/bursaries/", { params: { query: { status: (status || undefined) as never, cursor } as never } })) as Promise<{ results: Bursary[]; next?: string | null }>,
      ),
  });
}

function useRefresh() {
  const qc = useQueryClient();
  return () => Promise.all([qc.invalidateQueries({ queryKey: ["bursaries"] }), qc.invalidateQueries({ queryKey: ["invoices"] }), qc.invalidateQueries({ queryKey: ["balance"] })]);
}

export function useRequestBursary() {
  const refresh = useRefresh();
  return useMutation({ mutationFn: (body: BursaryInput) => unwrap(api.POST("/api/v1/fees/bursaries/", { body })), onSuccess: refresh });
}

export function useDecideBursary() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (v: { id: string; approve: boolean; note: string }) =>
      unwrap(api.POST("/api/v1/fees/bursaries/{id}/decide/", { params: { path: { id: v.id } }, body: { approve: v.approve, note: v.note } })),
    onSuccess: refresh,
  });
}

export function useEndBursary() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (v: { id: string; note: string }) =>
      unwrap(api.POST("/api/v1/fees/bursaries/{id}/end/", { params: { path: { id: v.id } }, body: { note: v.note } })),
    onSuccess: refresh,
  });
}

export async function downloadStatement(pupilId: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/fees/statement/{pupil_id}/pdf/", { params: { path: { pupil_id: pupilId } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The statement could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

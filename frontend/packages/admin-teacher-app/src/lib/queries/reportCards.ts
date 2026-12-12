import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { fetchAllPages, unwrap } from "./util";

export type ReportCard = components["schemas"]["ReportCard"];

export function useReportCards(term: string) {
  return useQuery({
    queryKey: ["report-cards", term], enabled: Boolean(term),
    queryFn: () =>
      fetchAllPages<ReportCard>((cursor) =>
        unwrap(api.GET("/api/v1/assessments/report-cards/", { params: { query: { term, cursor } as never } })) as Promise<{ results: ReportCard[]; next?: string | null }>,
      ),
  });
}

export function usePublishReportCards() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (scope: { term: string; stream?: string; classLevel?: string; allowIncomplete?: boolean; layout?: string }) =>
      unwrap(api.POST("/api/v1/assessments/report-cards/publish/", { body: { term: scope.term, stream: scope.stream ?? null, class_level: scope.classLevel ?? null, allow_incomplete: scope.allowIncomplete ?? false, layout: scope.layout ?? null } })),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["report-cards"] }); qc.invalidateQueries({ queryKey: ["term-results"] }); qc.invalidateQueries({ queryKey: ["remarks"] }); qc.invalidateQueries({ queryKey: ["annual"] }); },
  });
}

/** Fetches a PDF with the signed-in session and saves it. Throws the server's message on failure. */
export async function downloadReportCard(id: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/assessments/report-cards/{id}/pdf/", { params: { path: { id } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The report card could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

export async function downloadReceipt(id: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/payments/{id}/receipt-pdf/", { params: { path: { id } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The receipt could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

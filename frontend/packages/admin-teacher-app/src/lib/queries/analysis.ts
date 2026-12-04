import { useQuery } from "@tanstack/react-query";
import { api } from "../apiClient";
import { saveBlob } from "../download";
import { unwrap } from "./util";

export interface SheetPupil { pupil: string; name: string; admission_number: string; marks: Record<string, { score: number | null; grade: string }>; average: number | null; position: number | null }
export interface SubjectStat { subject: string; pupils: number; mean: number; median: number; highest: number; lowest: number; pass_mark: number; pass_rate: number; distribution: Record<string, number> }
export interface Analysis {
  sheet: { term: string; subjects: string[]; pupils: SheetPupil[] };
  subjects: SubjectStat[];
  highlights: { top: { name: string; average: number }[]; improved: { name: string; before: number; after: number; change: number }[]; needs_support: { name: string; average: number }[]; previous_term: string | null };
}

const q = (term: string, stream?: string, level?: string) => ({ term, ...(stream ? { stream } : { class_level: level }) });

export function useAnalysis(term: string, stream?: string, level?: string) {
  return useQuery({
    queryKey: ["analysis", term, stream, level], enabled: Boolean(term && (stream || level)),
    queryFn: () => unwrap(api.GET("/api/v1/assessments/analysis/", { params: { query: q(term, stream, level) } })) as unknown as Promise<Analysis>,
  });
}
export async function downloadAnalysis(term: string, fmt: "xlsx" | "pdf", stream?: string, level?: string) {
  const { data, error } = await api.GET("/api/v1/assessments/analysis/export/", { params: { query: { ...q(term, stream, level), fmt } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The file could not be created.");
  saveBlob(data as unknown as Blob, fmt === "pdf" ? "mark-sheet.pdf" : "results-analysis.xlsx");
}
export async function downloadTranscript(pupilId: string, name: string) {
  const { data, error } = await api.GET("/api/v1/assessments/analysis/transcript/{pupil_id}/", { params: { path: { pupil_id: pupilId } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The transcript could not be created.");
  saveBlob(data as unknown as Blob, `transcript-${name.replace(/\s+/g, "-").toLowerCase()}.pdf`);
}

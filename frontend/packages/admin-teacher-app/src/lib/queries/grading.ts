import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { unwrap } from "./util";

export type GradingScale = components["schemas"]["GradingScale"];
export type GradingBand = components["schemas"]["GradingBand"];
export type ScaleInput = { name: string; is_default?: boolean; class_level?: string | null; subject?: string | null; effective_from?: string | null };
export type BandInput = { grading_scale: string; min_score: number; max_score: number; grade_label: string; points?: number | null; comment_template?: string };

const KEY = ["grading-scales"];

export function useGradingScales() {
  return useQuery({
    queryKey: KEY,
    queryFn: async () => {
      const d = (await unwrap(api.GET("/api/v1/schools/grading-scales/"))) as unknown;
      return (Array.isArray(d) ? d : (d as { results: GradingScale[] }).results) as GradingScale[];
    },
  });
}

function useInvalidating<V, R>(fn: (v: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: KEY }) });
}

export const useCreateScale = () => useInvalidating((body: ScaleInput) => unwrap(api.POST("/api/v1/schools/grading-scales/", { body })));
export const useUpdateScale = () => useInvalidating(({ id, ...body }: ScaleInput & { id: string }) => unwrap(api.PATCH("/api/v1/schools/grading-scales/{id}/", { params: { path: { id } }, body })));
export const useDeleteScale = () => useInvalidating((id: string) => unwrap(api.DELETE("/api/v1/schools/grading-scales/{id}/", { params: { path: { id } } })));
export const useNewVersion = () => useInvalidating((id: string) => unwrap(api.POST("/api/v1/schools/grading-scales/{id}/new-version/", { params: { path: { id } } })));
export const useAddBand = () => useInvalidating((body: BandInput) => unwrap(api.POST("/api/v1/schools/grading-bands/", { body })));
export const useDeleteBand = () => useInvalidating((id: string) => unwrap(api.DELETE("/api/v1/schools/grading-bands/{id}/", { params: { path: { id } } })));

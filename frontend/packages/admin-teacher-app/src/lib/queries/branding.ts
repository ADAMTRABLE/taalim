import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { unwrap } from "./util";

export type Branding = components["schemas"]["Branding"];
export type BrandingChange = components["schemas"]["PatchedBrandingUpdateRequest"];
export type ImageKind = "logo" | "letterhead";

export function useBranding() {
  return useQuery({ queryKey: ["branding"], queryFn: () => unwrap(api.GET("/api/v1/branding/")) as Promise<Branding> });
}

export function useUpdateBranding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: BrandingChange) => unwrap(api.PATCH("/api/v1/branding/", { body })),
    onSuccess: (data) => qc.setQueryData(["branding"], data),
  });
}

export function useUploadImage(kind: ImageKind) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      unwrap(api.POST("/api/v1/branding/{kind}/", {
        params: { path: { kind } }, body: { file } as never,
        bodySerializer: ((b: { file: File }) => { const fd = new FormData(); fd.append("file", b.file); return fd; }) as never,
      })),
    onSuccess: (data) => { qc.setQueryData(["branding"], data); qc.invalidateQueries({ queryKey: ["branding-image", kind] }); },
  });
}

export function useRemoveImage(kind: ImageKind) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/branding/{kind}/", { params: { path: { kind } } })),
    onSuccess: (data) => { qc.setQueryData(["branding"], data); qc.removeQueries({ queryKey: ["branding-image", kind] }); },
  });
}

/** The stored picture as an object URL for an <img>; the endpoint needs the session so a plain src would not work. */
export function useBrandingImage(kind: ImageKind, present: boolean, version: string | null | undefined) {
  return useQuery({
    queryKey: ["branding-image", kind, version], enabled: present, staleTime: Infinity, gcTime: 60_000,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/branding/{kind}/", { params: { path: { kind } }, parseAs: "blob" });
      if (error || !data) throw error ?? new Error("Could not load the picture.");
      return URL.createObjectURL(data as unknown as Blob);
    },
  });
}

export async function downloadSample(document: "receipt" | "report-card") {
  const { data, error } = await api.GET("/api/v1/branding/preview/{document}/", { params: { path: { document } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The sample could not be created.");
  saveBlob(data as unknown as Blob, `sample-${document}.pdf`);
}

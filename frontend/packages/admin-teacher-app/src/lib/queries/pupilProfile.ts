import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { saveBlob } from "../download";
import { unwrap } from "./util";

export type PupilProfile = components["schemas"]["PupilProfileRead"];
export type ProfileChange = components["schemas"]["PatchedPupilProfileRequest"];

export function usePupilProfile(id: string | undefined) {
  return useQuery({
    queryKey: ["pupil-profile", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/pupils/{id}/profile/", { params: { path: { id: id! } } })) as Promise<PupilProfile>,
  });
}

export function useUpdateProfile(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ProfileChange) => unwrap(api.PATCH("/api/v1/pupils/{id}/profile/", { params: { path: { id } }, body })),
    onSuccess: async (data) => {
      qc.setQueryData(["pupil-profile", id], data);
      await qc.invalidateQueries({ queryKey: ["pupils"] });
    },
  });
}

export function usePupilPhoto(id: string, hasPhoto: boolean) {
  return useQuery({
    queryKey: ["pupil-photo", id, hasPhoto],
    enabled: hasPhoto,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/pupils/{id}/photo/", { params: { path: { id } }, parseAs: "blob" });
      if (error || !data) throw error ?? new Error("No photo");
      return URL.createObjectURL(data as unknown as Blob);
    },
    staleTime: Infinity,
  });
}

export function useUploadPhoto(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      unwrap(api.POST("/api/v1/pupils/{id}/photo/", {
        params: { path: { id } }, body: { file } as never,
        bodySerializer: ((b: { file: File }) => { const fd = new FormData(); fd.append("file", b.file); return fd; }) as never,
      })),
    onSuccess: (data) => { qc.setQueryData(["pupil-profile", id], data); qc.invalidateQueries({ queryKey: ["pupil-photo", id] }); },
  });
}

export function useRemovePhoto(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/pupils/{id}/photo/", { params: { path: { id } } })),
    onSuccess: (data) => { qc.setQueryData(["pupil-profile", id], data); qc.invalidateQueries({ queryKey: ["pupil-photo", id] }); },
  });
}

export async function downloadBioData(id: string, filename: string) {
  const { data, error } = await api.GET("/api/v1/pupils/{id}/bio-data/", { params: { path: { id } }, parseAs: "blob" });
  if (error || !data) throw error ?? new Error("The bio-data sheet could not be downloaded.");
  saveBlob(data as unknown as Blob, filename);
}

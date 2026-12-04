import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { looseDelete, looseGet, loosePost, loosePut } from "./loose";
import { fetchAllPages } from "./util";

export interface BuiltinRole { role: string; label: string; defaults: string[]; grants: string[]; revokes: string[]; effective: string[] }
export interface PlatformRole { id: string; name: string; description: string; is_active: boolean; permissions: string[]; users: number }
export interface PermissionCatalog {
  modules: { key: string; label: string }[]; actions: { key: string; label: string }[]; flags: string[];
  builtin_roles: BuiltinRole[]; platform_roles: PlatformRole[];
}
export interface SchoolRow { id: string; name: string; short_code: string; status?: string; phone?: string; email?: string }
export interface NewSchool {
  name: string; short_code: string; phone?: string; email?: string;
  admin?: { username_or_phone: string; password?: string; email?: string };
}
export interface CreatedSchool extends SchoolRow { first_admin?: { username_or_phone: string; temporary_password: string | null } }
export interface Switch { key: string; label: string; enabled: boolean; explicit: boolean; reason: string }

const CAT = ["platform-permissions"];

export const usePermissionCatalog = () => useQuery({ queryKey: CAT, queryFn: () => looseGet<PermissionCatalog>("/api/v1/platform/permissions/") });
export const useSchools = () =>
  useQuery({
    queryKey: ["platform-schools"],
    // The list is paged (25 at a time); follow it to the end so no school is missing from the pickers.
    queryFn: () =>
      fetchAllPages<SchoolRow>(async (cursor) => {
        const d = await looseGet<SchoolRow[] | { results: SchoolRow[]; next?: string | null }>(`/api/v1/schools/${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
        return Array.isArray(d) ? { results: d } : d;
      }),
  });
export function useCreateSchool() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: NewSchool) => loosePost<CreatedSchool>("/api/v1/schools/", b),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["platform-schools"] }),
  });
}
export const useSchoolOverrides = (role: string, school: string) =>
  useQuery({
    queryKey: ["platform-overrides", role, school],
    enabled: !!school,
    queryFn: () => looseGet<{ grants: string[]; revokes: string[] }>(`/api/v1/platform/roles/builtin/${role}/?school=${school}`),
  });

export function useSaveOverrides() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ role, school, grants, revokes, note }: { role: string; school: string; grants: string[]; revokes: string[]; note: string }) =>
      loosePut<unknown>(`/api/v1/platform/roles/builtin/${role}/`, { school: school || null, grants, revokes, note }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: CAT }); qc.invalidateQueries({ queryKey: ["platform-overrides"] }); },
  });
}
export function useSavePlatformRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...b }: { id?: string; name: string; description: string; permissions: string[]; is_active: boolean }) =>
      id ? loosePut<PlatformRole>(`/api/v1/platform/roles/${id}/`, b) : loosePost<PlatformRole>("/api/v1/platform/roles/", b),
    onSuccess: () => qc.invalidateQueries({ queryKey: CAT }),
  });
}
export function useDeletePlatformRole() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: string) => looseDelete<void>(`/api/v1/platform/roles/${id}/`), onSuccess: () => qc.invalidateQueries({ queryKey: CAT }) });
}
export const useSwitches = (school: string) =>
  useQuery({ queryKey: ["platform-switches", school], enabled: !!school, queryFn: () => looseGet<Switch[]>(`/api/v1/platform/approvals/schools/${school}/switches/`) });
export function useSetSwitch(school: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { action: string; enabled: boolean; reason: string }) => loosePut<Switch[]>(`/api/v1/platform/approvals/schools/${school}/switches/`, b),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["platform-switches", school] }),
  });
}

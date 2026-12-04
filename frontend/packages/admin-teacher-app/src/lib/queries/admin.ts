import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";

// Admin endpoints return plain JSON documents, so they are typed here rather than generated.
export interface AdminUser { id: string; username: string; name: string; role: string; custom_role: string | null; custom_role_name: string; is_active: boolean; last_login_at: string | null }
export interface CustomRoleRow { id: string; name: string; permissions: string[]; users: number }
export interface RoleCatalog {
  modules: { key: string; label: string }[]; actions: { key: string; label: string }[]; flags: { id: number; key: string }[];
  builtin_roles: { role: string; label: string; grants: string[] }[]; staff_roles: { value: string; label: string }[]; custom_roles: CustomRoleRow[];
}
export interface AuditRow { id: string; when: string; actor: string; actor_id: string | null; action: string; table: string; record_id: string; before: unknown; after: unknown }
export interface AuditPage { total: number; page: number; page_size: number; results: AuditRow[]; tables: string[]; actors: { id: string; username: string }[] }
export interface SchoolSettings {
  name: string; motto: string; registration_number: string; address: string; phone: string; email: string;
  term_count_per_year: number; default_communication_channel: string; data_retention_years: number;
}

/* eslint-disable @typescript-eslint/no-explicit-any */
const A = api as any;
const get = (path: string, query?: Record<string, string>) => unwrap(A.GET(path, { params: { query } }));
const send = (m: "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown, pk?: string) => unwrap(A[m](path, { params: { path: pk ? { pk } : undefined }, body }));

export const useAdminUsers = () => useQuery({ queryKey: ["admin-users"], refetchOnMount: "always", queryFn: () => get("/api/v1/admin/users/") as Promise<AdminUser[]> });
export const useRoleCatalog = () => useQuery({ queryKey: ["admin-roles"], refetchOnMount: "always", queryFn: () => get("/api/v1/admin/roles/") as Promise<RoleCatalog> });
export const useAuditLog = (q: Record<string, string>) => useQuery({ queryKey: ["audit-log", q], refetchOnMount: "always", queryFn: () => get("/api/v1/admin/audit-log/", q) as Promise<AuditPage> });
export const useSchoolSettings = () => useQuery({ queryKey: ["school-settings"], refetchOnMount: "always", queryFn: () => get("/api/v1/admin/settings/") as Promise<SchoolSettings> });

function useAct<T>(fn: (v: T) => Promise<unknown>, keys: string[]) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => Promise.all(keys.map((k) => qc.invalidateQueries({ queryKey: [k] }))) });
}
export const useUpdateUser = () => useAct((v: { id: string; role?: string; custom_role?: string | null; is_active?: boolean }) => { const { id, ...b } = v; return send("PATCH", "/api/v1/admin/users/{pk}/", b, id); }, ["admin-users", "admin-roles"]);
export const useResetStaffPassword = () => useMutation({ mutationFn: (id: string) => send("POST", "/api/v1/admin/users/{pk}/reset-password/", undefined, id) as Promise<{ temporary_password: string }> });
export const useSaveRole = () => useAct((v: { id?: string; name: string; permissions: string[] }) => v.id ? send("PUT", "/api/v1/admin/custom-roles/{pk}/", { name: v.name, permissions: v.permissions }, v.id) : send("POST", "/api/v1/admin/custom-roles/", { name: v.name, permissions: v.permissions }), ["admin-roles", "admin-users"]);
export const useDeleteRole = () => useAct((id: string) => send("DELETE", "/api/v1/admin/custom-roles/{pk}/", undefined, id), ["admin-roles"]);
export const useSaveSettings = () => useAct((v: SchoolSettings) => send("PUT", "/api/v1/admin/settings/", v), ["school-settings"]);
export const useChangeOwnPassword = () => useMutation({ mutationFn: (v: { old_password: string; new_password: string }) => send("POST", "/api/v1/admin/me/change-password/", v) });

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { unwrap } from "./util";

export type School = components["schemas"]["School"];
export type SchoolStatus = "active" | "suspended" | "archived";

/** One row of the platform register: a school's own details plus headline counts. Counts only — never records. */
export interface PlatformSchoolRow {
  id: string;
  name: string;
  short_code: string;
  status: SchoolStatus;
  subscription_tier: string;
  created_at: string;
  pupils: number;
  staff: number;
  staff_accounts: number;
  parent_accounts: number;
  last_sign_in: string | null;
}

export interface PlatformOverview {
  totals: { schools: number; active: number; suspended: number; archived: number; pupils: number; staff: number; parent_accounts: number };
  tiers: { tier: string; count: number }[];
  schools: PlatformSchoolRow[];
}

export interface NewSchool {
  name: string;
  short_code: string;
  subscription_tier: string;
  email?: string;
  phone?: string;
  admin_username?: string;
  admin_password?: string;
  admin_email?: string;
}

export interface SchoolDetails {
  name: string;
  motto: string;
  registration_number: string;
  address: string;
  phone: string;
  email: string;
  subscription_tier: string;
}

const OVERVIEW_KEY = ["platform", "overview"] as const;

export function usePlatformOverview() {
  return useQuery({
    queryKey: OVERVIEW_KEY,
    staleTime: 15_000,
    queryFn: () => unwrap(api.GET("/api/v1/schools/platform-overview/")) as unknown as Promise<PlatformOverview>,
  });
}

export function useSchoolDetails(id: string) {
  return useQuery({
    queryKey: ["platform", "school", id],
    queryFn: () => unwrap(api.GET("/api/v1/schools/{id}/", { params: { path: { id } } })) as Promise<School>,
  });
}

export function useRegisterSchool() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NewSchool) => unwrap(api.POST("/api/v1/schools/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: OVERVIEW_KEY }),
  });
}

export function useUpdateSchool(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<SchoolDetails>) =>
      unwrap(api.PATCH("/api/v1/schools/{id}/", { params: { path: { id } }, body: body as never })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: OVERVIEW_KEY });
      qc.invalidateQueries({ queryKey: ["platform", "school", id] });
    },
  });
}

export function useSetSchoolStatus(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (status: SchoolStatus) =>
      unwrap(api.POST("/api/v1/schools/{id}/set-status/", { params: { path: { id } }, body: { status } as never })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: OVERVIEW_KEY });
      qc.invalidateQueries({ queryKey: ["platform", "school", id] });
    },
  });
}

/** Asks the server to open one school. Returns that school's token pair; see lib/platformSession.ts for what happens next. */
export function useOpenSchool() {
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.POST("/api/v1/schools/{id}/enter/", { params: { path: { id } } })) as Promise<{ access: string; refresh: string }>,
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages } from "./util";

type Staff = components["schemas"]["Staff"];
type CreateStaffRequest = components["schemas"]["CreateStaffRequest"];

async function unwrap<T>(promise: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await promise;
  if (error) throw error;
  return data as T;
}

export function useStaffList() {
  return useQuery({
    queryKey: ["staff"],
    // Every page: a school with more than 25 staff must not silently lose people from the register.
    queryFn: () => fetchAllPages<Staff>(async (cursor) => (await unwrap(api.GET("/api/v1/staff/", { params: { query: cursor ? ({ cursor } as never) : {} } }))) as never),
  });
}

export function useUpdateStaff() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; body: Record<string, unknown> }) =>
      unwrap(api.PATCH("/api/v1/staff/{id}/", { params: { path: { id: v.id } }, body: v.body as never })),
    // Returned so the form only closes once the fresh record is in: reopening must never show stale values.
    onSuccess: () => Promise.all([queryClient.invalidateQueries({ queryKey: ["staff"] }), queryClient.invalidateQueries({ queryKey: ["teaching"] })]),
  });
}

export function useCreateStaff() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateStaffRequest) => unwrap(api.POST("/api/v1/staff/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["staff"] }),
  });
}

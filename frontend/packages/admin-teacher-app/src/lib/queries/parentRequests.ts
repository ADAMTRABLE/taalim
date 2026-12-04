import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

export type ParentRequest = components["schemas"]["ParentRequest"];
export type Issued = components["schemas"]["TemporaryPassword"];

export function useParentRequests(status: string) {
  return useQuery({
    queryKey: ["parent-requests", status],
    refetchOnMount: "always",
    queryFn: () =>
      fetchAllPages<ParentRequest>((cursor) =>
        unwrap(api.GET("/api/v1/guardians/requests/", { params: { query: { status: (status || undefined) as never, cursor } as never } })) as Promise<{ results: ParentRequest[]; next?: string | null }>,
      ),
  });
}

export function useResolveRequest() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; approve: boolean; note?: string }) =>
      unwrap(api.POST("/api/v1/guardians/requests/{id}/resolve/", { params: { path: { id: v.id } }, body: { approve: v.approve, note: v.note ?? "" } })) as Promise<Issued>,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["parent-requests"] }),
  });
}

export function useResetPortalPassword() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (guardianId: string) =>
      unwrap(api.POST("/api/v1/guardians/{id}/reset-portal-password/", { params: { path: { id: guardianId } } })) as Promise<Issued>,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["parent-requests"] }),
  });
}

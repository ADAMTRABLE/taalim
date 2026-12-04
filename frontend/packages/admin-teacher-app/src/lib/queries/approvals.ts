import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { looseGet, loosePost, loosePut } from "./loose";

export interface ChainStep { roles: string[] }
export interface ApprovalAction { key: string; label: string; description: string; enabled: boolean; chain: ChainStep[]; custom_chain: boolean }
export interface Catalogue {
  actions: ApprovalAction[]; built_in: { key: string; label: string; note: string }[];
  roles: { value: string; label: string }[]; platform_roles: { value: string; label: string }[];
}
export interface ApprovalRequest {
  id: string; action: string; summary: string; status: "pending" | "executed" | "rejected" | "cancelled" | "failed";
  requested_by: string; requested_at: string; step: number; steps: number; waiting_for: string[]; error: string;
  decisions?: { step: number; decision: string; by: string; note: string; self_approved: boolean; at: string }[];
}
export type Scope = "mine" | "to_approve" | "all";

const CAT = ["approval-catalogue"], REQ = ["approval-requests"];

export const useCatalogue = () => useQuery({ queryKey: CAT, queryFn: () => looseGet<Catalogue>("/api/v1/approvals/catalogue/") });
export const useRequests = (scope: Scope) => useQuery({ queryKey: [...REQ, scope], queryFn: () => looseGet<ApprovalRequest[]>(`/api/v1/approvals/requests/?scope=${scope}`) });

export function useDecide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, approve, note }: { id: string; approve: boolean; note?: string }) =>
      loosePost<ApprovalRequest>(`/api/v1/approvals/requests/${id}/decide/`, { decision: approve ? "approve" : "reject", note: note ?? "" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: REQ }),
  });
}
export function useCancelRequest() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (id: string) => loosePost<ApprovalRequest>(`/api/v1/approvals/requests/${id}/cancel/`), onSuccess: () => qc.invalidateQueries({ queryKey: REQ }) });
}
export function useSaveChain() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ key, chain }: { key: string; chain: ChainStep[] }) => loosePut<{ key: string; chain: ChainStep[] }>(`/api/v1/approvals/policies/${key}/`, { chain }),
    onSuccess: () => qc.invalidateQueries({ queryKey: CAT }),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type FeeStructure = components["schemas"]["FeeStructure"];
type FeeStructureRequest = components["schemas"]["FeeStructureRequest"];
type FeeItemRequest = components["schemas"]["FeeItemRequest"];
type Invoice = components["schemas"]["Invoice"];

export function useFeeStructures() {
  return useQuery({
    queryKey: ["fee-structures"],
    queryFn: () =>
      fetchAllPages<FeeStructure>((cursor) =>
        unwrap(api.GET("/api/v1/fees/fee-structures/", { params: { query: { cursor } } })) as Promise<{
          results: FeeStructure[];
          next?: string | null;
        }>,
      ),
  });
}

export function useCreateFeeStructure() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FeeStructureRequest) => unwrap(api.POST("/api/v1/fees/fee-structures/", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["fee-structures"] }),
  });
}

export function useAddFeeItem(structureId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: FeeItemRequest) =>
      unwrap(api.POST("/api/v1/fees/fee-structures/{id}/items/", { params: { path: { id: structureId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["fee-structures"] }),
  });
}

export function useRemoveFeeItem(structureId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (itemId: string) =>
      unwrap(
        api.DELETE("/api/v1/fees/fee-structures/{id}/items/{item_id}/", {
          params: { path: { id: structureId, item_id: itemId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["fee-structures"] }),
  });
}

export function usePublishFeeStructure(structureId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/fees/fee-structures/{id}/publish/", { params: { path: { id: structureId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["fee-structures"] }),
  });
}

export function useGenerateInvoices(structureId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/fees/fee-structures/{id}/generate-invoices/", { params: { path: { id: structureId } } }),
      ) as Promise<Invoice[]>,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["invoices"] });
      qc.invalidateQueries({ queryKey: ["balance"] });
    },
  });
}

export function useInvoices(filter: { term?: string; status?: string; pupil?: string }, enabled = true) {
  return useQuery({
    queryKey: ["invoices", filter], enabled,
    // A pupil-scoped list feeds the apply-credit choices, so always show current bills rather than a cached copy.
    refetchOnMount: filter.pupil ? "always" : true,
    queryFn: () =>
      fetchAllPages<Invoice>((cursor) =>
        unwrap(
          api.GET("/api/v1/fees/invoices/", {
            params: {
              query: { term: filter.term || undefined, status: (filter.status || undefined) as never, pupil: filter.pupil || undefined, cursor },
            },
          }),
        ) as Promise<{ results: Invoice[]; next?: string | null }>,
      ),
  });
}

export function usePupilBalance(pupilId: string | undefined) {
  return useQuery({
    queryKey: ["balance", pupilId],
    enabled: Boolean(pupilId),
    queryFn: () => unwrap(api.GET("/api/v1/fees/invoices/balance/", { params: { query: { pupil: pupilId! } } })),
  });
}

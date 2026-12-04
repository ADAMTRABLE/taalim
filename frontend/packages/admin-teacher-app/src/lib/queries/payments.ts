import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type Payment = components["schemas"]["Payment"];

export function usePayments(filter: { status?: string; method?: string }) {
  return useQuery({
    queryKey: ["payments", filter],
    queryFn: () =>
      fetchAllPages<Payment>((cursor) =>
        unwrap(
          api.GET("/api/v1/payments/", {
            params: {
              query: { status: (filter.status || undefined) as never, method: (filter.method || undefined) as never, cursor },
            },
          }),
        ) as Promise<{ results: Payment[]; next?: string | null }>,
      ),
  });
}

function useInvalidateMoney() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["payments"] });
    qc.invalidateQueries({ queryKey: ["invoices"] });
    qc.invalidateQueries({ queryKey: ["balance"] });
  };
}

export function useRecordPayment() {
  const invalidate = useInvalidateMoney();
  return useMutation({
    mutationFn: (body: { pupil: string; amount_minor_units: number; method: "cash" | "bank"; client_reference: string }) =>
      unwrap(api.POST("/api/v1/payments/record/", { body })),
    onSuccess: invalidate,
  });
}

export function useInitiateMobileMoney() {
  const invalidate = useInvalidateMoney();
  return useMutation({
    mutationFn: (body: { pupil: string; amount_minor_units: number }) =>
      unwrap(api.POST("/api/v1/payments/initiate-mobile-money/", { body })),
    onSuccess: invalidate,
  });
}

export function useReversePayment() {
  const invalidate = useInvalidateMoney();
  return useMutation({
    mutationFn: (vars: { id: string; reason: string }) =>
      unwrap(
        api.POST("/api/v1/payments/{id}/reverse/", { params: { path: { id: vars.id } }, body: { reason: vars.reason } }),
      ),
    onSuccess: invalidate,
  });
}

export function useApplyCredit() {
  const invalidate = useInvalidateMoney();
  return useMutation({
    mutationFn: (body: { pupil: string; target_line_ids?: string[]; amount_minor_units?: number }) =>
      unwrap(api.POST("/api/v1/payments/apply-credit/", { body })),
    onSuccess: invalidate,
  });
}

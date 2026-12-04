import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import { saveBlob } from "../download";
import { fetchAllPages, unwrap } from "./util";

// The finance endpoints return plain JSON documents, so they are typed here rather than generated.
export interface CashRow { time: string; receipt: string; pupil: string; admission_number: string; method: string; amount: number; cashier: string }
export interface CashClosed { is_closed: boolean; counted_cash: number; expected_cash: number; variance: number; note: string; closed_by: string; reopen_reason: string; changed_since_close: boolean }
export interface DaySummary {
  date: string; by_method: Record<string, { count: number; total: number }>; cash_by_cashier: Record<string, number>; rows: CashRow[];
  payment_count: number; cash_reversed_out: number; cash_refunded_out: number; expected_cash: number; total_received: number; closed: CashClosed | null;
}
export interface ClassRow { class: string; pupils: number; fees_billed: number; discounts: number; brought_forward: number; carried_out: number; total_due: number; collected: number; balance: number; rate: number | null }
export interface Collections { term: string; rows: ClassRow[]; total: ClassRow }
export interface ArrearsRow { class: string; pupil: string; admission_number: string; balance: number; oldest_term: string; terms_owing: number; parent_phone: string }
export interface Arrears { rows: ArrearsRow[]; total: number; pupils: number }
export interface Refund { id: string; pupil: string; pupil_name: string; admission_number: string; payment: string; amount_minor_units: number; method: string; reason: string; status: string; status_label: string; requested_by_name: string; decision_note: string; payout_reference: string }
export interface Refundable { id: string; receipt: string; paid_at: string; method: string; amount: number; refundable: number }
export interface CarryRow { pupil_id: string; pupil: string; admission_number: string; amount: number; from_terms: string }

const get = (path: string, query?: Record<string, string>) => unwrap((api as any).GET(path, { params: { query } })); // eslint-disable-line @typescript-eslint/no-explicit-any
const post = (path: string, body: unknown, pathParams?: Record<string, string>) => unwrap((api as any).POST(path, { params: { path: pathParams }, body })); // eslint-disable-line @typescript-eslint/no-explicit-any

export const useDaySummary = (date: string) => useQuery({ queryKey: ["cash-up", date], queryFn: () => get("/api/v1/finance/cash-up/", { date }) as Promise<DaySummary>, refetchOnMount: "always" });
export const useCashHistory = () => useQuery({ queryKey: ["cash-up-history"], queryFn: () => get("/api/v1/finance/cash-up/history/") as Promise<{ date: string; expected_cash: number; counted_cash: number; variance: number; is_closed: boolean; closed_by: string; note: string }[]>, refetchOnMount: "always" });
export const useCollections = (term: string) => useQuery({ queryKey: ["collections", term], enabled: !!term, queryFn: () => get("/api/v1/finance/collections/", { term }) as Promise<Collections> });
export const useArrears = (term: string) => useQuery({ queryKey: ["arrears", term], queryFn: () => get("/api/v1/finance/arrears/", term ? { term } : undefined) as Promise<Arrears> });
export const useCarryPreview = (term: string) => useQuery({ queryKey: ["carry-preview", term], enabled: !!term, refetchOnMount: "always", queryFn: () => get("/api/v1/finance/carry-forward/", { term }) as Promise<CarryRow[]> });
export const useRefundable = (pupil: string) => useQuery({ queryKey: ["refundable", pupil], enabled: !!pupil, queryFn: () => get("/api/v1/finance/refundable-payments/", { pupil }) as Promise<Refundable[]> });
export const useRefunds = (status: string) => useQuery({
  queryKey: ["refunds", status], refetchOnMount: "always",
  queryFn: () => fetchAllPages<Refund>((cursor) => get("/api/v1/finance/refunds/", { ...(status ? { status } : {}), ...(cursor ? { cursor } : {}) }) as Promise<{ results: Refund[]; next?: string | null }>),
});

function useAct<T>(fn: (v: T) => Promise<unknown>, keys: string[][]) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => Promise.all([...keys.map((k) => qc.invalidateQueries({ queryKey: k })), qc.invalidateQueries({ queryKey: ["balance"] }), qc.invalidateQueries({ queryKey: ["invoices"] })]) });
}
export const useCloseDay = () => useAct((v: { date: string; counted_cash: number; note: string }) => post("/api/v1/finance/cash-up/close/", v), [["cash-up"], ["cash-up-history"]]);
export const useReopenDay = () => useAct((v: { date: string; reason: string }) => post("/api/v1/finance/cash-up/reopen/", v), [["cash-up"], ["cash-up-history"]]);
export const useRequestRefund = () => useAct((v: { payment: string; amount_minor_units: number; method: string; reason: string }) => post("/api/v1/finance/refunds/", v), [["refunds"], ["refundable"]]);
export const useDecideRefund = () => useAct((v: { id: string; approve: boolean; note: string }) => post("/api/v1/finance/refunds/{id}/decide/", { approve: v.approve, note: v.note }, { id: v.id }), [["refunds"], ["refundable"]]);
export const usePayRefund = () => useAct((v: { id: string; reference: string }) => post("/api/v1/finance/refunds/{id}/pay/", { reference: v.reference }, { id: v.id }), [["refunds"], ["cash-up"]]);
export const useApplyCarry = () => useAct((v: { term: string }) => post("/api/v1/finance/carry-forward/", v), [["carry-preview"], ["arrears"], ["collections"]]);
export const useOpeningBalance = () => useAct((v: { pupil: string; term: string; amount: number; note: string }) => post("/api/v1/finance/opening-balance/", v), [["arrears"], ["collections"]]);

export async function downloadFinance(path: string, query: Record<string, string>, filename: string) {
  const { data, error } = await (api as any).GET(path, { params: { query }, parseAs: "blob" }); // eslint-disable-line @typescript-eslint/no-explicit-any
  if (error || !data) throw error ?? new Error("The file could not be downloaded.");
  saveBlob(data as Blob, filename);
}

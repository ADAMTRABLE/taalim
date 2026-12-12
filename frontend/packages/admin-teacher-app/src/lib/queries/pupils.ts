import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";

type Pupil = components["schemas"]["Pupil"];
type Enrollment = components["schemas"]["Enrollment"];
type Transfer = components["schemas"]["Transfer"];

async function unwrap<T>(promise: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await promise;
  if (error) throw error;
  return data as T;
}

// --- Pupils --------------------------------------------------------

export function usePupils() {
  return useQuery({
    queryKey: ["pupils"],
    queryFn: () => unwrap(api.GET("/api/v1/pupils/")).then((d) => (d as { results: Pupil[] }).results),
  });
}

export function usePupil(id: string | undefined) {
  return useQuery({
    queryKey: ["pupils", id],
    queryFn: () => unwrap(api.GET("/api/v1/pupils/{id}/", { params: { path: { id: id! } } })) as Promise<Pupil>,
    enabled: !!id,
  });
}

/**
 * There is no bare `POST /pupils/` on the backend by design (Stage 1
 * §10 — a pupil can't exist without an enrollment) — this always goes
 * through /pupils/admit/, which creates both atomically.
 */
export interface AdmitPupilInput {
  admission_number: string;
  first_name: string;
  last_name: string;
  other_names?: string;
  date_of_birth?: string;
  sex?: string;
  admission_date?: string;
  academic_year: string;
  class_level?: string;
  stream?: string;
  confirm_duplicate?: boolean;
}

export function useAdmitPupil() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AdmitPupilInput) => unwrap(api.POST("/api/v1/pupils/admit/", { body: body as never })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["pupils"] }),
  });
}

export interface PromotePupilInput {
  academic_year: string;
  class_level?: string;
  stream?: string;
  enrollment_type?: "promoted" | "repeated" | "transferred_in";
}

export function usePromotePupil(pupilId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: PromotePupilInput) =>
      unwrap(api.POST("/api/v1/pupils/{id}/promote/", { params: { path: { id: pupilId } }, body: body as never })),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pupils"] });
      queryClient.invalidateQueries({ queryKey: ["enrollments", pupilId] });
    },
  });
}

export interface TransferOutInput {
  destination_school_name?: string;
  reason?: string;
  transfer_date?: string;
}

export function useTransferPupilOut(pupilId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TransferOutInput) =>
      unwrap(api.POST("/api/v1/pupils/{id}/transfer-out/", { params: { path: { id: pupilId } }, body: body as never })),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pupils"] });
      queryClient.invalidateQueries({ queryKey: ["pupils", pupilId] });
      queryClient.invalidateQueries({ queryKey: ["enrollments", pupilId] });
      queryClient.invalidateQueries({ queryKey: ["transfers", pupilId] });
    },
  });
}

// --- Enrollment / transfer history (filtered by pupil) ---

export function useEnrollmentsForPupil(pupilId: string | undefined) {
  return useQuery({
    queryKey: ["enrollments", pupilId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/pupils/enrollments/", { params: { query: { pupil: pupilId! } as { cursor?: string } } })).then(
        (d) => (d as { results: Enrollment[] }).results,
      ),
    enabled: !!pupilId,
  });
}

export function useTransfersForPupil(pupilId: string | undefined) {
  return useQuery({
    queryKey: ["transfers", pupilId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/pupils/transfers/", { params: { query: { pupil: pupilId! } } })).then(
        (d) => (d as { results: Transfer[] }).results,
      ),
    enabled: !!pupilId,
  });
}

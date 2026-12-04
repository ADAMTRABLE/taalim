import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";

type Guardian = components["schemas"]["Guardian"];
type PupilGuardian = components["schemas"]["PupilGuardian"];

async function unwrap<T>(promise: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await promise;
  if (error) throw error;
  return data as T;
}

// --- Guardians --------------------------------------------------------

export function useGuardians() {
  return useQuery({
    queryKey: ["guardians"],
    queryFn: () => unwrap(api.GET("/api/v1/guardians/")).then((d) => (d as { results: Guardian[] }).results),
  });
}

export interface CreateGuardianInput {
  first_name: string;
  last_name: string;
  phone?: string;
  email?: string;
  national_id?: string;
}

export function useCreateGuardian() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateGuardianInput) => unwrap(api.POST("/api/v1/guardians/", { body: body as never })) as Promise<Guardian>,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["guardians"] }),
  });
}

// --- Pupil <-> Guardian links, filtered by pupil (Phase 3 backend addition) ---

export function usePupilGuardianLinks(pupilId: string | undefined) {
  return useQuery({
    queryKey: ["pupil-guardian-links", pupilId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/guardians/pupil-links/", { params: { query: { pupil: pupilId! } } })).then(
        (d) => (d as { results: PupilGuardian[] }).results,
      ),
    enabled: !!pupilId,
  });
}

export interface LinkGuardianInput {
  guardianId: string;
  pupil: string;
  relationship_type: "mother" | "father" | "guardian" | "other";
  is_primary_contact?: boolean;
  permission_level?: "full" | "view_only" | "no_payment";
  priority_order?: number;
}

/**
 * `guardianId` is a MUTATION VARIABLE, not a hook argument — a hook
 * argument gets captured at render time, which breaks the "create a
 * guardian, then immediately link the newly-returned ID" flow (the
 * ID doesn't exist yet when the component first renders). Passing it
 * through mutate() instead means the value used is always the one
 * from the actual call, not a stale render's closure.
 */
export function useLinkGuardianToPupil() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ guardianId, ...body }: LinkGuardianInput) =>
      unwrap(api.POST("/api/v1/guardians/{id}/link-to-pupil/", { params: { path: { id: guardianId } }, body: body as never })),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["pupil-guardian-links", variables.pupil] });
    },
  });
}

export function useUnlinkGuardian() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ linkId }: { linkId: string; pupilId: string }) =>
      api.DELETE("/api/v1/guardians/pupil-links/{id}/", { params: { path: { id: linkId } } }),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["pupil-guardian-links", variables.pupilId] });
    },
  });
}

/** Gives a guardian a parent-portal login (username = their phone). The password is returned ONCE. */
export function useCreatePortalAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (guardianId: string) =>
      unwrap(api.POST("/api/v1/guardians/{id}/create-portal-account/", { params: { path: { id: guardianId } }, body: {} })) as Promise<
        components["schemas"]["PortalAccountCreated"]
      >,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["guardians"] }),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";
import type { ClassScope, QueuedEntry, SyncResponse } from "../offline/attendanceQueue";

type PupilAttendance = components["schemas"]["PupilAttendance"];

/** Attendance already recorded for a date (all pupils; the page narrows to the roster). */
export function useAttendanceForDate(date: string) {
  return useQuery({
    queryKey: ["attendance", date],
    enabled: Boolean(date),
    queryFn: () =>
      fetchAllPages<PupilAttendance>((cursor) =>
        unwrap(api.GET("/api/v1/attendance/", { params: { query: { date, cursor } } })) as Promise<{
          results: PupilAttendance[];
          next?: string | null;
        }>,
      ),
  });
}

export interface MarkEntry {
  pupil: string;
  status: "present" | "absent" | "late" | "excused";
}

/** The online path: one call marks the whole register. Throws TypeError if the network is down. */
export function useBulkMarkAttendance() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: { date: string; scope: ClassScope; entries: MarkEntry[] }) =>
      unwrap(
        api.POST("/api/v1/attendance/bulk-mark/", {
          body: {
            date: vars.date,
            term: vars.scope.term,
            stream: vars.scope.stream ?? null,
            class_level: vars.scope.classLevel ?? null,
            entries: vars.entries.map((e) => ({ ...e, reason_code: "" })),
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["attendance"] }),
  });
}

/** The replay path used by the offline queue (not a hook — the queue lives outside React). */
export async function syncAttendanceBatch(scope: ClassScope, entries: QueuedEntry[]): Promise<SyncResponse> {
  const { data, error } = await api.POST("/api/v1/attendance/sync-offline/", {
    body: {
      term: scope.term,
      stream: scope.stream ?? null,
      class_level: scope.classLevel ?? null,
      entries: entries.map((e) => ({
        pupil: e.pupil,
        date: e.date,
        status: e.status,
        reason_code: e.reasonCode,
        client_timestamp: e.clientTimestamp,
        idempotency_key: e.idempotencyKey,
      })),
    },
  });
  if (error) throw error;
  return data as unknown as SyncResponse;
}

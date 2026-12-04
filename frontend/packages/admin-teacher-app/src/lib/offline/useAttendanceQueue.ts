import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAuthStore } from "../authStore";
import { decodeJwtClaims } from "../jwt";
import { AttendanceQueue, type FlushOutcome, type QueueStorage } from "./attendanceQueue";
import { syncAttendanceBatch } from "../queries/attendance";

const queues = new Map<string, AttendanceQueue>();

/** One queue instance per (school, user) so two teachers sharing a device never see or replay each other's marks. */
function queueFor(storageKey: string): AttendanceQueue {
  let q = queues.get(storageKey);
  if (!q) {
    let storage: QueueStorage;
    try {
      storage = window.localStorage;
      storage.getItem(storageKey); // throws in some private modes
    } catch {
      const mem = new Map<string, string>();
      storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => void mem.set(k, v), removeItem: (k) => void mem.delete(k) };
    }
    q = new AttendanceQueue(storage, storageKey);
    queues.set(storageKey, q);
  }
  return q;
}

function subscribeOnline(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

export function useOnlineStatus(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
}

const RETRY_MS = 30_000;

/**
 * The attendance queue for the signed-in user, plus auto-replay: on mount,
 * whenever the browser reports it's back online, and on a slow timer (the
 * `online` event is unreliable on flaky rural links, so we also just try).
 */
export function useAttendanceQueue() {
  const tokens = useAuthStore((s) => s.tokens);
  const claims = tokens ? decodeJwtClaims(tokens.access) : null;
  const storageKey = `sms.attendanceQueue.v1:${claims?.school_id ?? "none"}:${String(claims?.user_id ?? "anon")}`;
  const queue = useMemo(() => queueFor(storageKey), [storageKey]);
  const entries = useSyncExternalStore(queue.subscribe, queue.getSnapshot);
  const online = useOnlineStatus();
  const queryClient = useQueryClient();

  const [syncing, setSyncing] = useState(false);
  const [lastOutcome, setLastOutcome] = useState<FlushOutcome | null>(null);

  const flush = useCallback(async () => {
    if (queue.getSnapshot().length === 0) return null;
    setSyncing(true);
    try {
      const outcome = await queue.flush(syncAttendanceBatch);
      setLastOutcome(outcome);
      if (outcome.syncedCount > 0 || outcome.conflicts.length > 0) {
        await queryClient.invalidateQueries({ queryKey: ["attendance"] });
      }
      return outcome;
    } finally {
      setSyncing(false);
    }
  }, [queue, queryClient]);

  useEffect(() => {
    if (online) void flush();
  }, [online, flush]);

  useEffect(() => {
    const id = window.setInterval(() => {
      if (navigator.onLine && queue.getSnapshot().length > 0) void flush();
    }, RETRY_MS);
    return () => window.clearInterval(id);
  }, [flush, queue]);

  return { queue, entries, online, syncing, flush, lastOutcome, dismissOutcome: () => setLastOutcome(null) };
}

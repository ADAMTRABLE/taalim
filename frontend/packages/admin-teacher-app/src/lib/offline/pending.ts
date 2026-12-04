/**
 * How many attendance marks are parked on this device across every
 * school/user queue. Used on the sign-in screen: if the phone is
 * reopened with no signal, the teacher is told their register is safe
 * and will be sent after they sign in — rather than left wondering.
 */
export const QUEUE_PREFIX = "sms.attendanceQueue.v1:";

export interface KeyValueStore {
  readonly length: number;
  key(index: number): string | null;
  getItem(key: string): string | null;
}

export function pendingQueuedCount(storage: KeyValueStore): number {
  let total = 0;
  try {
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i);
      if (!key?.startsWith(QUEUE_PREFIX)) continue;
      const parsed: unknown = JSON.parse(storage.getItem(key) ?? "[]");
      if (Array.isArray(parsed)) total += parsed.length;
    }
  } catch {
    /* unreadable storage: report what we counted */
  }
  return total;
}

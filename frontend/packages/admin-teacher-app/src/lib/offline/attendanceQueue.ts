/**
 * Offline attendance queue.
 *
 * Marks that couldn't reach the server are parked here (persisted to
 * storage so a closed tab / dead battery doesn't lose a register) and
 * replayed through POST /attendance/sync-offline, whose server-side
 * contract is: process in client_timestamp order, idempotency keys make
 * replays safe, and an entry whose record changed on the server AFTER it
 * was queued is reported as a conflict rather than silently overwritten.
 *
 * Framework-free on purpose: React reads it through useSyncExternalStore
 * (see useAttendanceQueue), and tests drive it with an in-memory storage.
 */

export type AttendanceStatus = "present" | "absent" | "late" | "excused";

export interface ClassScope {
  term: string;
  stream?: string;
  classLevel?: string;
}

export interface QueuedEntry extends ClassScope {
  idempotencyKey: string;
  pupil: string;
  date: string; // YYYY-MM-DD
  status: AttendanceStatus;
  reasonCode: string;
  clientTimestamp: string; // ISO — when the teacher made the mark
  /** Set when the server rejected the batch for a non-network reason (e.g. not the class teacher). */
  error?: string;
}

export interface SyncConflict {
  pupil: string;
  date: string;
  reason: string;
  server_status: string;
  attempted_status: string;
}

export interface SyncResponse {
  applied: unknown[];
  conflicts: SyncConflict[];
}

export type SendBatch = (scope: ClassScope, entries: QueuedEntry[]) => Promise<SyncResponse>;

export interface FlushOutcome {
  /** True if the flush stopped because the network was unreachable — everything stays queued. */
  offline: boolean;
  syncedCount: number;
  conflicts: SyncConflict[];
  /** Batches the server refused outright; their entries stay queued with `error` set. */
  rejected: { scope: ClassScope; message: string }[];
}

export interface QueueStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** fetch() rejects with a TypeError when the network is down; HTTP errors never reach this. */
export function isNetworkError(err: unknown): boolean {
  return err instanceof TypeError;
}

function newKey(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c?.randomUUID) return c.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

const scopeKey = (s: ClassScope) => `${s.term}|${s.stream ?? ""}|${s.classLevel ?? ""}`;

export class AttendanceQueue {
  private entries: QueuedEntry[] = [];
  private listeners = new Set<() => void>();
  private inFlight: Promise<FlushOutcome> | null = null;

  private storage: QueueStorage;
  private storageKey: string;

  constructor(storage: QueueStorage, storageKey: string) {
    this.storage = storage;
    this.storageKey = storageKey;
    this.entries = this.load();
  }

  // --- external-store surface for React --------------------------------
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  /** Stable reference between changes, as useSyncExternalStore requires. */
  getSnapshot = (): readonly QueuedEntry[] => this.entries;

  // --- mutations ---------------------------------------------------------
  /**
   * Queue a mark. A newer mark for the same pupil+date replaces the older
   * one: only the final decision matters, and replaying "absent → present"
   * would just burn a pointless audit trail entry.
   */
  enqueue(input: Omit<QueuedEntry, "idempotencyKey" | "clientTimestamp" | "error">, now = new Date()): QueuedEntry {
    const entry: QueuedEntry = { ...input, idempotencyKey: newKey(), clientTimestamp: now.toISOString() };
    this.set([...this.entries.filter((e) => !(e.pupil === entry.pupil && e.date === entry.date)), entry]);
    return entry;
  }

  discard(idempotencyKey: string) {
    this.set(this.entries.filter((e) => e.idempotencyKey !== idempotencyKey));
  }

  clear() {
    this.set([]);
  }

  // --- replay ----------------------------------------------------------
  flush(send: SendBatch): Promise<FlushOutcome> {
    // One flush at a time: the `online` event, the interval and a button press can all fire together.
    if (this.inFlight) return this.inFlight;
    this.inFlight = this.doFlush(send).finally(() => {
      this.inFlight = null;
    });
    return this.inFlight;
  }

  private async doFlush(send: SendBatch): Promise<FlushOutcome> {
    const outcome: FlushOutcome = { offline: false, syncedCount: 0, conflicts: [], rejected: [] };
    const groups = new Map<string, QueuedEntry[]>();
    for (const e of this.entries) {
      const k = scopeKey(e);
      groups.set(k, [...(groups.get(k) ?? []), e]);
    }

    for (const batch of groups.values()) {
      const scope: ClassScope = { term: batch[0].term, stream: batch[0].stream, classLevel: batch[0].classLevel };
      try {
        const result = await send(scope, batch);
        // Applied AND conflicted entries are both resolved: the former landed,
        // the latter are surfaced to the teacher and must not be retried blindly.
        const sentKeys = new Set(batch.map((b) => b.idempotencyKey));
        this.set(this.entries.filter((e) => !sentKeys.has(e.idempotencyKey)));
        outcome.syncedCount += result.applied.length;
        outcome.conflicts.push(...result.conflicts);
      } catch (err) {
        if (isNetworkError(err)) {
          outcome.offline = true;
          break; // no point trying other batches
        }
        const message = describeError(err);
        const sentKeys = new Set(batch.map((b) => b.idempotencyKey));
        this.set(this.entries.map((e) => (sentKeys.has(e.idempotencyKey) ? { ...e, error: message } : e)));
        outcome.rejected.push({ scope, message });
      }
    }
    return outcome;
  }

  // --- persistence -----------------------------------------------------
  private set(next: QueuedEntry[]) {
    this.entries = next;
    try {
      if (next.length === 0) this.storage.removeItem(this.storageKey);
      else this.storage.setItem(this.storageKey, JSON.stringify(next));
    } catch {
      /* storage full/blocked: the queue still works for this session, it just won't survive a reload */
    }
    this.listeners.forEach((l) => l());
  }

  private load(): QueuedEntry[] {
    try {
      const raw = this.storage.getItem(this.storageKey);
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? (parsed as QueuedEntry[]) : [];
    } catch {
      return [];
    }
  }
}

function describeError(err: unknown): string {
  if (err && typeof err === "object") {
    const detail = (err as { detail?: unknown }).detail;
    if (detail) return String(detail);
  }
  return "The server rejected this batch.";
}

export class MemoryStorage implements QueueStorage {
  private data = new Map<string, string>();
  getItem(k: string) { return this.data.get(k) ?? null; }
  setItem(k: string, v: string) { this.data.set(k, v); }
  removeItem(k: string) { this.data.delete(k); }
}

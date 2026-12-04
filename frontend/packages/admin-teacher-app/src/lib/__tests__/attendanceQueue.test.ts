import { describe, expect, it, vi } from "vitest";
import { AttendanceQueue, MemoryStorage, type QueuedEntry, type SendBatch } from "../offline/attendanceQueue";

const scopeA = { term: "t1", stream: "blue" };
const scopeB = { term: "t1", stream: "red" };
const mark = (pupil: string, status: "present" | "absent" = "present", scope = scopeA, date = "2026-03-02") => ({
  ...scope, pupil, date, status, reasonCode: "",
});
const ok = (applied = 1): SendBatch => vi.fn(async (_s, entries: QueuedEntry[]) => ({ applied: entries.slice(0, applied), conflicts: [] }));

describe("AttendanceQueue", () => {
  it("persists to storage and reloads in a new instance (survives a closed tab)", () => {
    const storage = new MemoryStorage();
    new AttendanceQueue(storage, "q").enqueue(mark("p1"));
    expect(new AttendanceQueue(storage, "q").getSnapshot()).toHaveLength(1);
  });

  it("keeps separate queues per storage key (one per user)", () => {
    const storage = new MemoryStorage();
    new AttendanceQueue(storage, "q:alice").enqueue(mark("p1"));
    expect(new AttendanceQueue(storage, "q:bob").getSnapshot()).toHaveLength(0);
  });

  it("a newer mark for the same pupil+date replaces the older one", () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1", "absent"));
    q.enqueue(mark("p1", "present"));
    expect(q.getSnapshot().map((e) => e.status)).toEqual(["present"]);
    q.enqueue(mark("p1", "absent", scopeA, "2026-03-03")); // different day: kept
    expect(q.getSnapshot()).toHaveLength(2);
  });

  it("changes the snapshot reference and notifies subscribers on every mutation", () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    const listener = vi.fn();
    q.subscribe(listener);
    const before = q.getSnapshot();
    q.enqueue(mark("p1"));
    expect(q.getSnapshot()).not.toBe(before);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("flush sends one batch per class scope and empties the queue on success", async () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1")); q.enqueue(mark("p2")); q.enqueue(mark("p3", "present", scopeB));
    const send = ok(99);
    const out = await q.flush(send);
    expect(send).toHaveBeenCalledTimes(2);
    expect(out).toMatchObject({ offline: false, syncedCount: 3 });
    expect(q.getSnapshot()).toHaveLength(0);
  });

  it("a network failure leaves everything queued and reports offline", async () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1")); q.enqueue(mark("p3", "present", scopeB));
    const send = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const out = await q.flush(send);
    expect(out.offline).toBe(true);
    expect(send).toHaveBeenCalledTimes(1); // gave up after the first unreachable batch
    expect(q.getSnapshot()).toHaveLength(2);
    expect(q.getSnapshot().every((e) => !e.error)).toBe(true);
  });

  it("conflicts are reported and removed from the queue, not retried", async () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1", "absent"));
    const conflict = { pupil: "p1", date: "2026-03-02", reason: "server_record_changed_after_client_queued_action", server_status: "late", attempted_status: "absent" };
    const out = await q.flush(async () => ({ applied: [], conflicts: [conflict] }));
    expect(out.conflicts).toEqual([conflict]);
    expect(q.getSnapshot()).toHaveLength(0);
  });

  it("a server rejection keeps entries, tags them with the reason, and still tries other batches", async () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1")); q.enqueue(mark("p3", "present", scopeB));
    const send: SendBatch = vi.fn(async (scope, entries) => {
      if (scope.stream === "blue") throw { detail: "You are not the class teacher for this stream/class this term." };
      return { applied: entries, conflicts: [] };
    });
    const out = await q.flush(send);
    expect(out.rejected).toHaveLength(1);
    expect(out.syncedCount).toBe(1);
    const left = q.getSnapshot();
    expect(left).toHaveLength(1);
    expect(left[0].error).toMatch(/class teacher/);
  });

  it("concurrent flush calls share one in-flight request", async () => {
    const q = new AttendanceQueue(new MemoryStorage(), "q");
    q.enqueue(mark("p1"));
    const send = ok();
    await Promise.all([q.flush(send), q.flush(send), q.flush(send)]);
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("tolerates corrupt or unavailable storage", () => {
    const storage = new MemoryStorage();
    storage.setItem("q", "{not json");
    expect(new AttendanceQueue(storage, "q").getSnapshot()).toEqual([]);
    const throwing = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("full"); }, removeItem: () => {} };
    const q = new AttendanceQueue(throwing, "q");
    expect(() => q.enqueue(mark("p1"))).not.toThrow();
    expect(q.getSnapshot()).toHaveLength(1);
  });
});

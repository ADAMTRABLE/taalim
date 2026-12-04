import { describe, expect, it } from "vitest";
import { pendingQueuedCount, QUEUE_PREFIX } from "./pending";

function fake(entries: Record<string, string>) {
  const keys = Object.keys(entries);
  return { length: keys.length, key: (i: number) => keys[i] ?? null, getItem: (k: string) => entries[k] ?? null };
}

describe("pendingQueuedCount", () => {
  it("adds up every school/user queue and ignores other keys", () => {
    const s = fake({
      [`${QUEUE_PREFIX}s1:u1`]: JSON.stringify([{}, {}, {}]),
      [`${QUEUE_PREFIX}s1:u2`]: JSON.stringify([{}]),
      "something.else": JSON.stringify([{}, {}]),
    });
    expect(pendingQueuedCount(s)).toBe(4);
  });
  it("is 0 when nothing is queued, and survives corrupt data", () => {
    expect(pendingQueuedCount(fake({}))).toBe(0);
    expect(pendingQueuedCount(fake({ [`${QUEUE_PREFIX}x`]: "{not json" }))).toBe(0);
  });
});

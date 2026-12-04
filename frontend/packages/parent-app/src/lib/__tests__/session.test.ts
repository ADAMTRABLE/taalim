import { beforeEach, describe, expect, it, vi } from "vitest";

class MemoryStorage {
  private m = new Map<string, string>();
  get length() { return this.m.size; }
  key(i: number) { return [...this.m.keys()][i] ?? null; }
  getItem(k: string) { return this.m.get(k) ?? null; }
  setItem(k: string, v: string) { this.m.set(k, v); }
  removeItem(k: string) { this.m.delete(k); }
  // Object.keys(storage) must list stored keys, like a real Storage.
  keys() { return [...this.m.keys()]; }
}

function storage() {
  const s = new MemoryStorage();
  return new Proxy(s, {
    ownKeys: () => s.keys(),
    getOwnPropertyDescriptor: (_t, k) => (s.keys().includes(String(k)) ? { enumerable: true, configurable: true, value: "" } : undefined),
  });
}

const jwt = (claims: object) => `h.${btoa(JSON.stringify(claims))}.s`;

async function freshSession() {
  vi.resetModules();
  return (await import("../session")).session;
}

describe("parent session", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", storage());
    vi.stubGlobal("sessionStorage", storage());
  });

  it("does not persist tokens unless the parent opts in", async () => {
    const s = await freshSession();
    s.signIn({ access: jwt({ user_id: "u1" }), refresh: "r" }, "kjs", false);
    expect(localStorage.getItem("sms.parent.session.v1")).toBeNull();
    expect(s.getInfo()).toEqual({ school: "kjs", userId: "u1", persistent: false });
  });

  it("restores an opted-in session after a reload", async () => {
    const first = await freshSession();
    first.signIn({ access: jwt({ user_id: "u1" }), refresh: "r" }, "kjs", true);
    const second = await freshSession(); // new page load
    expect(second.getInfo()?.persistent).toBe(true);
    expect(second.getTokens()?.refresh).toBe("r");
  });

  it("keeps the stored refresh token current when the API client rotates it", async () => {
    const s = await freshSession();
    s.signIn({ access: jwt({ user_id: "u1" }), refresh: "r1" }, "kjs", true);
    s.setTokens({ access: jwt({ user_id: "u1" }), refresh: "r2" });
    expect(JSON.parse(localStorage.getItem("sms.parent.session.v1")!).tokens.refresh).toBe("r2");
  });

  it("sign-out wipes tokens and every cached child record, in both storages", async () => {
    const s = await freshSession();
    s.signIn({ access: jwt({ user_id: "u1" }), refresh: "r" }, "kjs", true);
    localStorage.setItem("sms.parent.cache.kjs.u1.children", "{}");
    sessionStorage.setItem("sms.parent.cache.kjs.u1.child.x", "{}");
    localStorage.setItem("sms.parent.lastSchool", "kjs"); // harmless convenience, may stay
    s.signOut();
    expect(s.getTokens()).toBeNull();
    expect(s.getInfo()).toBeNull();
    expect(localStorage.getItem("sms.parent.session.v1")).toBeNull();
    expect(localStorage.getItem("sms.parent.cache.kjs.u1.children")).toBeNull();
    expect(sessionStorage.getItem("sms.parent.cache.kjs.u1.child.x")).toBeNull();
    expect(localStorage.getItem("sms.parent.lastSchool")).toBe("kjs");
  });

  it("a failed refresh (setTokens(null)) signs the parent out", async () => {
    const s = await freshSession();
    s.signIn({ access: jwt({ user_id: "u1" }), refresh: "r" }, "kjs", true);
    s.setTokens(null);
    expect(s.getInfo()).toBeNull();
    expect(localStorage.getItem("sms.parent.session.v1")).toBeNull();
  });
});

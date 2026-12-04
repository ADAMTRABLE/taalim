import { describe, expect, it, vi } from "vitest";
import { InMemoryTokenStore } from "../authTokens";

describe("InMemoryTokenStore", () => {
  it("starts with no tokens", () => {
    const store = new InMemoryTokenStore();
    expect(store.getTokens()).toBeNull();
  });

  it("returns whatever was set", () => {
    const store = new InMemoryTokenStore();
    store.setTokens({ access: "a", refresh: "r" });
    expect(store.getTokens()).toEqual({ access: "a", refresh: "r" });
  });

  it("notifies subscribers on every change, including to null", () => {
    const store = new InMemoryTokenStore();
    const listener = vi.fn();
    store.subscribe(listener);

    store.setTokens({ access: "a", refresh: "r" });
    store.setTokens(null);

    expect(listener).toHaveBeenCalledTimes(2);
    expect(listener).toHaveBeenNthCalledWith(1, { access: "a", refresh: "r" });
    expect(listener).toHaveBeenNthCalledWith(2, null);
  });

  it("stops notifying a subscriber after it unsubscribes", () => {
    const store = new InMemoryTokenStore();
    const listener = vi.fn();
    const unsubscribe = store.subscribe(listener);

    unsubscribe();
    store.setTokens({ access: "a", refresh: "r" });

    expect(listener).not.toHaveBeenCalled();
  });

  it("supports multiple independent subscribers", () => {
    const store = new InMemoryTokenStore();
    const listenerA = vi.fn();
    const listenerB = vi.fn();
    store.subscribe(listenerA);
    store.subscribe(listenerB);

    store.setTokens({ access: "a", refresh: "r" });

    expect(listenerA).toHaveBeenCalledTimes(1);
    expect(listenerB).toHaveBeenCalledTimes(1);
  });
});

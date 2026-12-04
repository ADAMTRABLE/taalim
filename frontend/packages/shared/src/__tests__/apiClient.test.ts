import { afterEach, describe, expect, it, vi } from "vitest";
import { createApiClient } from "../apiClient";
import { InMemoryTokenStore } from "../authTokens";

const BASE_URL = "http://localhost:8000";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("createApiClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("attaches the current access token as a Bearer header", async () => {
    const tokenStore = new InMemoryTokenStore();
    tokenStore.setTokens({ access: "initial-access", refresh: "initial-refresh" });

    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ name: "Kampala Junior School" }));
    vi.stubGlobal("fetch", fetchMock);

    const client = createApiClient({ baseUrl: BASE_URL, tokenStore, onAuthExpired: vi.fn() });
    await client.GET("/api/v1/schools/me/");

    const [request] = fetchMock.mock.calls[0];
    expect(request.headers.get("Authorization")).toBe("Bearer initial-access");
  });

  it("on a 401, refreshes once and retries the original request with the new token", async () => {
    const tokenStore = new InMemoryTokenStore();
    tokenStore.setTokens({ access: "expired-access", refresh: "valid-refresh" });

    const fetchMock = vi.fn().mockImplementation((input: Request | string) => {
      const url = typeof input === "string" ? input : input.url;
      if (url.includes("/auth/refresh/")) {
        return Promise.resolve(jsonResponse({ access: "new-access", refresh: "valid-refresh" }));
      }
      // The protected endpoint: fail once (simulating an expired token), succeed after.
      const request = input as Request;
      if (request.headers.get("Authorization") === "Bearer expired-access") {
        return Promise.resolve(jsonResponse({ detail: "token expired" }, 401));
      }
      return Promise.resolve(jsonResponse({ name: "Kampala Junior School" }));
    });
    vi.stubGlobal("fetch", fetchMock);

    const onAuthExpired = vi.fn();
    const client = createApiClient({ baseUrl: BASE_URL, tokenStore, onAuthExpired });
    const result = await client.GET("/api/v1/schools/me/");

    expect(onAuthExpired).not.toHaveBeenCalled();
    expect(tokenStore.getTokens()?.access).toBe("new-access");
    expect(result.data).toEqual({ name: "Kampala Junior School" });
  });

  it("clears tokens and calls onAuthExpired when the refresh itself fails", async () => {
    const tokenStore = new InMemoryTokenStore();
    tokenStore.setTokens({ access: "expired-access", refresh: "also-invalid-refresh" });

    const fetchMock = vi.fn().mockImplementation((input: Request | string) => {
      const url = typeof input === "string" ? input : input.url;
      if (url.includes("/auth/refresh/")) {
        return Promise.resolve(jsonResponse({ detail: "refresh invalid" }, 401));
      }
      return Promise.resolve(jsonResponse({ detail: "token expired" }, 401));
    });
    vi.stubGlobal("fetch", fetchMock);

    const onAuthExpired = vi.fn();
    const client = createApiClient({ baseUrl: BASE_URL, tokenStore, onAuthExpired });
    await client.GET("/api/v1/schools/me/");

    expect(onAuthExpired).toHaveBeenCalledTimes(1);
    expect(tokenStore.getTokens()).toBeNull();
  });

  it("does not attempt a refresh at all when there were no tokens to begin with", async () => {
    const tokenStore = new InMemoryTokenStore(); // never logged in

    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ detail: "unauthenticated" }, 401));
    vi.stubGlobal("fetch", fetchMock);

    const onAuthExpired = vi.fn();
    const client = createApiClient({ baseUrl: BASE_URL, tokenStore, onAuthExpired });
    await client.GET("/api/v1/schools/me/");

    const refreshCalls = fetchMock.mock.calls.filter((call) => {
      const input = call[0];
      const url = typeof input === "string" ? input : input.url;
      return url.includes("/auth/refresh/");
    });
    expect(refreshCalls).toHaveLength(0);
    expect(onAuthExpired).toHaveBeenCalledTimes(1);
  });
});

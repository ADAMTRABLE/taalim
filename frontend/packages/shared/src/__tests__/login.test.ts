import { afterEach, describe, expect, it, vi } from "vitest";
import { login } from "../login";

describe("login", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns access and refresh tokens on success", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ access: "acc123", refresh: "ref456" }),
      }),
    );

    const tokens = await login("http://localhost:8000", {
      username_or_phone: "admin_a",
      password: "pw",
      school: "kjs",
    });

    expect(tokens).toEqual({ access: "acc123", refresh: "ref456" });
  });

  it("posts to the full /api/v1/auth/login/ path, not a truncated one", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ access: "a", refresh: "r" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await login("http://localhost:8000", { username_or_phone: "x", password: "y" });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/login/",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("throws a LoginError with the backend's detail message on 401", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: async () => ({ detail: "No active account found with the given credentials" }),
      }),
    );

    await expect(login("http://localhost:8000", { username_or_phone: "x", password: "wrong" })).rejects.toEqual({
      status: 401,
      detail: "No active account found with the given credentials",
    });
  });

  it("falls back to a generic message when the error body isn't JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        json: async () => {
          throw new Error("not json");
        },
      }),
    );

    await expect(login("http://localhost:8000", { username_or_phone: "x", password: "y" })).rejects.toMatchObject({
      status: 500,
    });
  });

  it("omits the school field entirely for a platform-admin login", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ access: "a", refresh: "r" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await login("http://localhost:8000", { username_or_phone: "platform", password: "y" });

    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.school).toBeUndefined();
  });
});

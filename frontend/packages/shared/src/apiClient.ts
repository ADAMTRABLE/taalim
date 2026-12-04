import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./generated/api-types";
import type { TokenStore } from "./authTokens";

export interface CreateApiClientOptions {
  /**
   * The API's ORIGIN only (e.g. "http://localhost:8000"), NOT
   * including "/api/v1" — the generated path keys from the OpenAPI
   * schema already include that prefix (drf-spectacular emits full
   * paths starting from root), so openapi-fetch's own baseUrl must
   * be the bare origin or every request duplicates the prefix.
   */
  baseUrl: string;
  tokenStore: TokenStore;
  /** Called when a refresh attempt fails outright — the app should route to /login. */
  onAuthExpired: () => void;
}

/**
 * Wraps openapi-fetch's generated client (bound to the real backend's
 * OpenAPI schema — see generate-types script) with two pieces of
 * behavior every authenticated request needs:
 *
 *   1. Attach the current access token as a Bearer header.
 *   2. On a 401, attempt exactly one silent refresh via
 *      /api/v1/auth/refresh/ and retry the original request. If the
 *      refresh itself fails, clear tokens and call onAuthExpired()
 *      rather than looping.
 *
 * This mirrors Part 9's "tenant context is resolved from the
 * authenticated user's token" model — the client never sends a
 * school identifier itself; the backend derives tenant scope from
 * whichever token is attached.
 */
export function createApiClient({ baseUrl, tokenStore, onAuthExpired }: CreateApiClientOptions) {
  const client = createClient<paths>({ baseUrl });

  let refreshInFlight: Promise<boolean> | null = null;

  async function attemptRefresh(): Promise<boolean> {
    const tokens = tokenStore.getTokens();
    if (!tokens) return false;

    if (!refreshInFlight) {
      refreshInFlight = (async () => {
        try {
          const response = await fetch(`${baseUrl}/api/v1/auth/refresh/`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ refresh: tokens.refresh }),
          });
          if (!response.ok) return false;
          const data = (await response.json()) as { access: string; refresh?: string };
          tokenStore.setTokens({ access: data.access, refresh: data.refresh ?? tokens.refresh });
          return true;
        } catch {
          return false;
        } finally {
          refreshInFlight = null;
        }
      })();
    }
    return refreshInFlight;
  }

  const authMiddleware: Middleware = {
    async onRequest({ request }) {
      const tokens = tokenStore.getTokens();
      if (tokens?.access) {
        request.headers.set("Authorization", `Bearer ${tokens.access}`);
      }
      return request;
    },
    async onResponse({ request, response }) {
      if (response.status !== 401) return response;

      const refreshed = await attemptRefresh();
      if (!refreshed) {
        tokenStore.setTokens(null);
        onAuthExpired();
        return response;
      }

      // Retry the original request once, with the new access token.
      const tokens = tokenStore.getTokens();
      const retryRequest = new Request(request, {
        headers: { ...Object.fromEntries(request.headers), Authorization: `Bearer ${tokens?.access}` },
      });
      return fetch(retryRequest);
    },
  };

  client.use(authMiddleware);

  return client;
}

export type ApiClient = ReturnType<typeof createApiClient>;

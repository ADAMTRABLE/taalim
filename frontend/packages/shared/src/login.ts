import type { AuthTokens } from "./authTokens";

export interface LoginRequest {
  username_or_phone: string;
  password: string;
  /** School short_code — omit for a Platform Super Administrator login. See apps/accounts/serializers.py. */
  school?: string;
}

export interface LoginError {
  status: number;
  detail: string;
}

/**
 * The generated schema types this response using the LOGIN REQUEST
 * shape, not the actual token response — a known drf-spectacular
 * limitation with TokenObtainPairView, which has no dedicated
 * response serializer for spectacular to introspect (see
 * apps/accounts/serializers.py: TenantScopedTokenObtainPairView).
 * Typed by hand here instead of trusting the generated type for this
 * one endpoint, rather than silently accepting an inaccurate type.
 */
interface LoginResponseBody {
  access: string;
  refresh: string;
}

/**
 * Login is a plain fetch, not routed through the ApiClient created by
 * createApiClient() — there's no access token to attach yet, and a
 * 401 here means "wrong credentials," not "token expired," so the
 * refresh-and-retry middleware doesn't apply.
 *
 * `baseUrl` here is the bare API origin (e.g. "http://localhost:8000"),
 * matching createApiClient's baseUrl convention — see its docstring
 * for why "/api/v1" isn't included there.
 */
export async function login(baseUrl: string, body: LoginRequest): Promise<AuthTokens> {
  const response = await fetch(`${baseUrl}/api/v1/auth/login/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let detail = "Could not sign in. Check the details and try again.";
    try {
      const data = await response.json();
      detail = typeof data === "object" && data && "detail" in data ? String((data as { detail: unknown }).detail) : detail;
    } catch {
      // response body wasn't JSON — keep the default message
    }
    throw { status: response.status, detail } satisfies LoginError;
  }

  const data = (await response.json()) as LoginResponseBody;
  return { access: data.access, refresh: data.refresh };
}

/**
 * Part 10 of the blueprint describes JWT access tokens (short-lived)
 * plus a refresh token stored in an httpOnly cookie, rotated on use.
 *
 * KNOWN DEVIATION FROM THE BLUEPRINT, documented rather than silently
 * assumed: the actual backend built in this project (see
 * apps/accounts/serializers.py's TenantScopedTokenObtainPairSerializer)
 * returns BOTH tokens in the JSON response body — standard
 * djangorestframework-simplejwt behavior — not as an httpOnly cookie.
 * The backend was never extended to set a cookie. Until that's done,
 * this client holds the refresh token in memory alongside the access
 * token, which is honest about what the current backend actually
 * supports, not a simulation of the blueprint's cookie-based design.
 * Switching to cookie-based refresh later is a backend change plus a
 * small change to `refreshTokens()` below — the rest of the app
 * (anything using `ApiClient`) would not need to change.
 */

export interface AuthTokens {
  access: string;
  refresh: string;
}

export interface TokenStore {
  getTokens(): AuthTokens | null;
  setTokens(tokens: AuthTokens | null): void;
}

/**
 * A minimal in-memory token store. Each app (admin-teacher-app,
 * parent-app) wraps this in its own state layer (Zustand, React
 * context, etc.) for reactivity — this class itself has no framework
 * dependency, matching the "shared package has no UI framework
 * assumptions" boundary from Part 7.
 */
export class InMemoryTokenStore implements TokenStore {
  private tokens: AuthTokens | null = null;
  private listeners = new Set<(tokens: AuthTokens | null) => void>();

  getTokens(): AuthTokens | null {
    return this.tokens;
  }

  setTokens(tokens: AuthTokens | null): void {
    this.tokens = tokens;
    for (const listener of this.listeners) listener(tokens);
  }

  subscribe(listener: (tokens: AuthTokens | null) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
}

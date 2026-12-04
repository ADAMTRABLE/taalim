export interface JwtClaims {
  school_id: string | null;
  role: string;
  exp: number;
  [key: string]: unknown;
}

/**
 * Decodes the JWT payload WITHOUT verifying the signature — this is
 * purely for reading claims already trusted because the backend
 * issued the token (Part 9: school_id/role are embedded at login by
 * TenantScopedTokenObtainPairSerializer). Never use this to make a
 * security decision; the backend re-validates the token on every
 * request regardless of what the frontend reads out of it here.
 */
export function decodeJwtClaims(token: string): JwtClaims | null {
  try {
    const payload = token.split(".")[1];
    const decoded = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(decoded) as JwtClaims;
  } catch {
    return null;
  }
}

import { describe, expect, it } from "vitest";
import { decodeJwtClaims } from "../jwt";

// A real JWT structure with header.payload.signature, base64url-encoded,
// matching what apps.accounts.serializers.TenantScopedTokenObtainPairSerializer
// actually embeds (school_id, role claims).
function makeFakeJwt(payload: object): string {
  const encode = (obj: object) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode(payload)}.fake-signature`;
}

describe("decodeJwtClaims", () => {
  it("decodes school_id and role from a well-formed token", () => {
    const token = makeFakeJwt({ school_id: "abc-123", role: "school_admin", exp: 9999999999 });
    const claims = decodeJwtClaims(token);
    expect(claims?.school_id).toBe("abc-123");
    expect(claims?.role).toBe("school_admin");
  });

  it("decodes a null school_id for a platform admin token", () => {
    const token = makeFakeJwt({ school_id: null, role: "platform_super_admin", exp: 9999999999 });
    const claims = decodeJwtClaims(token);
    expect(claims?.school_id).toBeNull();
    expect(claims?.role).toBe("platform_super_admin");
  });

  it("returns null for a malformed token rather than throwing", () => {
    expect(decodeJwtClaims("not-a-real-jwt")).toBeNull();
    expect(decodeJwtClaims("")).toBeNull();
    expect(decodeJwtClaims("a.b")).toBeNull();
  });
});

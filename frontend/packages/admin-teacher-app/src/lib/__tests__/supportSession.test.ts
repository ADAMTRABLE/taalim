import { describe, expect, it } from "vitest";
import { supportClaims } from "../supportSession";

function token(payload: Record<string, unknown>) {
  return `x.${btoa(JSON.stringify(payload))}.y`;
}

describe("supportClaims", () => {
  it("recognises a platform administrator who opened a school", () => {
    const c = supportClaims(token({ role: "platform_super_admin", school_id: "s1", support_session: true, school_name: "Alpha Primary" }));
    expect(c).toEqual({ active: true, schoolName: "Alpha Primary", schoolId: "s1" });
  });
  it("is not active for an ordinary sign-in or for the platform sign-in", () => {
    expect(supportClaims(token({ role: "school_admin", school_id: "s1" })).active).toBe(false);
    expect(supportClaims(token({ role: "platform_super_admin", school_id: null })).active).toBe(false);
  });
  it("is not active without a school, even if the flag is present, or with no token", () => {
    expect(supportClaims(token({ role: "platform_super_admin", school_id: null, support_session: true })).active).toBe(false);
    expect(supportClaims(undefined).active).toBe(false);
  });
});

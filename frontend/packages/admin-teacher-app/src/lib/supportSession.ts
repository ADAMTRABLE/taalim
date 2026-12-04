import type { AuthTokens } from "@sms/shared";
import { tokenStore } from "./authStore";
import { decodeJwtClaims } from "./jwt";
import { loosePost } from "./queries/loose";

/**
 * The platform administrator "opens" a school: the server hands back a short-lived token for that one school
 * (see apps/core/platform_services.open_school). The platform sign-in is kept here, in memory only, so
 * "Back to platform" restores it without signing in again. Signing out forgets it.
 */
let platformTokens: AuthTokens | null = null;

tokenStore.subscribe((tokens) => {
  if (!tokens) platformTokens = null;
});

export interface OpenedSchool { id: string; name: string; short_code: string }

export async function openSchool(schoolId: string, reason = ""): Promise<OpenedSchool> {
  const current = tokenStore.getTokens();
  if (!current) throw new Error("Sign in first.");
  const data = await loosePost<{ access: string; school: OpenedSchool }>(`/api/v1/platform/schools/${schoolId}/open/`, { reason });
  // Keep the platform's own sign-in (not one for a school) so the refresh token still belongs to the platform administrator.
  if (!platformTokens) platformTokens = current;
  tokenStore.setTokens({ access: data.access, refresh: platformTokens.refresh });
  return data.school;
}

/** Leave the opened school and go back to the platform administrator's own session. */
export function exitSchool(): void {
  if (platformTokens) {
    const back = platformTokens;
    platformTokens = null;
    tokenStore.setTokens(back);
  }
}

export interface SupportClaims { active: boolean; schoolName: string; schoolId: string | null }

/** Reads the support-session facts out of the current access token (display only; the server decides what is allowed). */
export function supportClaims(access: string | undefined): SupportClaims {
  const c = access ? decodeJwtClaims(access) : null;
  return {
    active: c?.support_session === true && !!c?.school_id,
    schoolName: typeof c?.school_name === "string" ? c.school_name : "",
    schoolId: (c?.school_id as string | null | undefined) ?? null,
  };
}

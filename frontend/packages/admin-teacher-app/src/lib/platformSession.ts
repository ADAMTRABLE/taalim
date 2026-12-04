import type { AuthTokens } from "@sms/shared";
import { tokenStore } from "./authStore";
import { queryClient } from "./queryClient";

/**
 * The Platform Super Administrator can open one school at a time. Opening swaps the token in use for that
 * school's token (the server treats it like the school administrator's own sign-in, confined to that school)
 * and keeps the platform sign-in here, in memory only, so "Back to platform" needs no password.
 *
 * Both swaps empty the query cache: nothing fetched while inside one school may be shown inside another
 * school or on the platform home screen.
 */
let platformTokens: AuthTokens | null = null;

// Signing out (or a failed refresh) clears every token; the saved platform sign-in must go with them.
tokenStore.subscribe((tokens) => {
  if (tokens === null) platformTokens = null;
});

export function enterSchoolSession(schoolTokens: AuthTokens): void {
  // Only the first call saves the platform tokens: if they were saved again from inside a school, the
  // school's own token would be kept as "the platform's".
  if (!platformTokens) platformTokens = tokenStore.getTokens();
  tokenStore.setTokens(schoolTokens);
  queryClient.clear();
}

export function hasPlatformSession(): boolean {
  return platformTokens !== null;
}

/** Restores the platform sign-in. Returns false when there is none saved (the person must sign in again). */
export function returnToPlatform(): boolean {
  if (!platformTokens) return false;
  const saved = platformTokens;
  platformTokens = null;
  tokenStore.setTokens(saved);
  queryClient.clear();
  return true;
}

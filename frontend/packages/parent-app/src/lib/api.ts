import { createApiClient, login as sharedLogin } from "@sms/shared";
import { session } from "./session";

export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export const api = createApiClient({
  baseUrl: API_BASE_URL,
  tokenStore: session,
  onAuthExpired: () => session.signOut(),
});

export async function signIn(school: string, phone: string, password: string, keep: boolean) {
  const tokens = await sharedLogin(API_BASE_URL, { school: school.trim().toLowerCase(), username_or_phone: phone.trim(), password });
  session.signIn(tokens, school.trim().toLowerCase(), keep);
}

/** Turns an API error body into one sentence a parent can act on. */
export function messageFrom(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (error && typeof error === "object") {
    const e = error as Record<string, unknown>;
    if (typeof e.detail === "string") return e.detail;
    const first = Object.values(e).flat()[0];
    if (typeof first === "string") return first;
  }
  return fallback;
}

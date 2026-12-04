import { create } from "zustand";
import { InMemoryTokenStore, type AuthTokens } from "@sms/shared";

/**
 * The shared package's InMemoryTokenStore has no framework dependency
 * (Part 7: the shared package makes no UI-framework assumptions).
 * This module is the one place that wraps it in Zustand for this
 * app's reactivity — the parent-app (Phase 8's bandwidth-constrained
 * bundle) can wrap the exact same InMemoryTokenStore in something
 * lighter than Zustand without any change to @sms/shared itself.
 */
export const tokenStore = new InMemoryTokenStore();

interface AuthState {
  tokens: AuthTokens | null;
  isAuthenticated: boolean;
  setTokens: (tokens: AuthTokens | null) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>((set) => {
  // Keep Zustand's state in sync with the underlying store, in either direction.
  tokenStore.subscribe((tokens) => set({ tokens, isAuthenticated: tokens !== null }));

  return {
    tokens: tokenStore.getTokens(),
    isAuthenticated: tokenStore.getTokens() !== null,
    setTokens: (tokens) => tokenStore.setTokens(tokens),
    logout: () => tokenStore.setTokens(null),
  };
});

import { createApiClient } from "@sms/shared";
import { tokenStore } from "./authStore";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export const api = createApiClient({
  baseUrl: API_BASE_URL,
  tokenStore,
  onAuthExpired: () => {
    // A hard redirect rather than a router navigate() — this fires
    // from deep inside a fetch middleware, outside React's render
    // tree, so there's no router context available to call into.
    window.location.href = "/login";
  },
});

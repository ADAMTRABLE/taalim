import { useSyncExternalStore } from "react";

/** Hash routing: no router library, and it works from a static host or file cache. */
const subscribe = (cb: () => void) => {
  window.addEventListener("hashchange", cb);
  return () => window.removeEventListener("hashchange", cb);
};
const snapshot = () => window.location.hash.slice(1) || "/";

export const useRoute = () => useSyncExternalStore(subscribe, snapshot);
export const go = (path: string) => {
  window.location.hash = path;
};

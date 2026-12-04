/**
 * Tiny stale-while-revalidate cache (the parent app deliberately has no
 * React Query — see the bundle budget in the README).
 *
 *  - Shows cached data immediately, then refreshes in the background.
 *  - If the refresh fails (no signal), the old data stays on screen and the
 *    UI says when it was last updated.
 *  - Persisted per school+user so one phone shared by two parents never mixes.
 */
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { session } from "./session";

interface Entry<T> {
  data: T;
  at: number;
}

const memory = new Map<string, Entry<unknown>>();

function storageKey(key: string): string | null {
  const info = session.getInfo();
  return info ? `sms.parent.cache.${info.school}.${info.userId}.${key}` : null;
}

function load<T>(key: string): Entry<T> | null {
  const sk = storageKey(key);
  if (!sk) return null;
  const hit = memory.get(sk) as Entry<T> | undefined;
  if (hit) return hit;
  try {
    const store = session.getInfo()?.persistent ? localStorage : sessionStorage;
    const raw = store.getItem(sk);
    if (raw) {
      const entry = JSON.parse(raw) as Entry<T>;
      memory.set(sk, entry);
      return entry;
    }
  } catch {
    /* ignore */
  }
  return null;
}

function save<T>(key: string, data: T) {
  const sk = storageKey(key);
  if (!sk) return;
  const entry: Entry<T> = { data, at: Date.now() };
  memory.set(sk, entry);
  try {
    (session.getInfo()?.persistent ? localStorage : sessionStorage).setItem(sk, JSON.stringify(entry));
  } catch {
    /* quota — memory copy still works for this visit */
  }
}

export function clearCache(keyPrefix?: string) {
  for (const k of [...memory.keys()]) if (!keyPrefix || k.includes(`.${keyPrefix}`)) memory.delete(k);
}

export interface Cached<T> {
  data: T | undefined;
  /** Epoch ms of the data on screen, or null if none. */
  updatedAt: number | null;
  loading: boolean; // nothing to show yet
  refreshing: boolean;
  error: string | null; // set only if the latest refresh failed
  reload: () => void;
}

export function useCached<T>(key: string, fetcher: () => Promise<T>): Cached<T> {
  const [entry, setEntry] = useState<Entry<T> | null>(() => load<T>(key));
  const [refreshing, setRefreshing] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;

  const run = useCallback(() => {
    let cancelled = false;
    setRefreshing(true);
    fetchRef
      .current()
      .then((data) => {
        if (cancelled) return;
        save(key, data);
        setEntry({ data, at: Date.now() });
        setError(null);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : "Could not refresh.");
      })
      .finally(() => {
        if (!cancelled) setRefreshing(false);
      });
    return () => {
      cancelled = true;
    };
  }, [key]);

  useEffect(() => {
    setEntry(load<T>(key));
    setError(null);
    return run();
  }, [key, run]);

  return { data: entry?.data, updatedAt: entry?.at ?? null, loading: !entry && refreshing, refreshing, error, reload: () => void run() };
}

/** Online/offline flag for disabling actions that need a connection. */
export function useOnline(): boolean {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("online", cb);
      window.addEventListener("offline", cb);
      return () => {
        window.removeEventListener("online", cb);
        window.removeEventListener("offline", cb);
      };
    },
    () => navigator.onLine,
  );
}

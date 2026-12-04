/** Shared helpers for query hooks. */

export async function unwrap<T>(promise: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await promise;
  if (error) throw error;
  return data as T;
}

interface Page<T> {
  results: T[];
  next?: string | null;
}

/** Follows cursor pagination to the end. Used for rosters, where a class can exceed one 25-row page. */
export async function fetchAllPages<T>(fetchPage: (cursor?: string) => Promise<Page<T>>): Promise<T[]> {
  const all: T[] = [];
  let cursor: string | undefined;
  for (let i = 0; i < 50; i++) {
    const page = await fetchPage(cursor);
    all.push(...page.results);
    if (!page.next) break;
    cursor = new URL(page.next).searchParams.get("cursor") ?? undefined;
    if (!cursor) break;
  }
  return all;
}

/** Turns any DRF error shape into one human sentence. */
export function errorMessage(err: unknown, fallback = "Something went wrong — please try again."): string {
  if (!err) return fallback;
  if (typeof err === "string") return err;
  if (Array.isArray(err)) return err.map((e) => errorMessage(e, "")).filter(Boolean).join(" ") || fallback;
  if (typeof err === "object") {
    const obj = err as Record<string, unknown>;
    if (obj.detail) return String(obj.detail);
    const parts = Object.entries(obj).map(([key, value]) => {
      const msg = errorMessage(value, "");
      if (!msg) return "";
      return key === "non_field_errors" ? msg : `${key.replace(/_/g, " ")}: ${msg}`;
    });
    const joined = parts.filter(Boolean).join(" ");
    return joined || fallback;
  }
  return fallback;
}

import { api } from "../apiClient";
import { unwrap } from "./util";

/**
 * The generated API types are rebuilt from the backend schema; endpoints added since then are called through this
 * loose view of the same client, so sign-in, token refresh and error handling are the same as everywhere else.
 * Replace a call with the typed `api` once the schema types are regenerated.
 */
interface LooseClient {
  GET: (path: string) => Promise<{ data?: unknown; error?: unknown }>;
  POST: (path: string, init?: { body?: unknown }) => Promise<{ data?: unknown; error?: unknown }>;
  PUT: (path: string, init?: { body?: unknown }) => Promise<{ data?: unknown; error?: unknown }>;
  PATCH: (path: string, init?: { body?: unknown }) => Promise<{ data?: unknown; error?: unknown }>;
  DELETE: (path: string) => Promise<{ data?: unknown; error?: unknown }>;
}
const client = api as unknown as LooseClient;

export const looseGet = <T,>(path: string) => unwrap<T>(client.GET(path) as Promise<{ data?: T; error?: unknown }>);
export const loosePost = <T,>(path: string, body?: unknown) => unwrap<T>(client.POST(path, { body }) as Promise<{ data?: T; error?: unknown }>);
export const loosePut = <T,>(path: string, body: unknown) => unwrap<T>(client.PUT(path, { body }) as Promise<{ data?: T; error?: unknown }>);
export const loosePatch = <T,>(path: string, body: unknown) => unwrap<T>(client.PATCH(path, { body }) as Promise<{ data?: T; error?: unknown }>);
export const looseDelete = <T,>(path: string) => unwrap<T>(client.DELETE(path) as Promise<{ data?: T; error?: unknown }>);

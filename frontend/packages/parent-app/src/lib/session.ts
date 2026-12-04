/**
 * Session handling for the parent app.
 *
 * Unlike the staff app (refresh token in memory only), a parent can tick
 * "Keep me signed in on this phone". That stores the refresh token in
 * localStorage so reopening the app — including with no signal — shows the
 * last data fetched instead of a login box. It is opt-in per device and
 * everything is wiped on sign-out. Default is the safer in-memory behaviour.
 */
import type { AuthTokens, TokenStore } from "@sms/shared";

const KEY = "sms.parent.session.v1";

interface Stored {
  tokens: AuthTokens;
  school: string;
}

export interface SessionInfo {
  school: string;
  userId: string;
  persistent: boolean;
}

function readStored(): Stored | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Stored) : null;
  } catch {
    return null;
  }
}

function claim(token: string, name: string): string {
  try {
    const p = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return String(p[name] ?? "");
  } catch {
    return "";
  }
}

type Listener = () => void;

class Session implements TokenStore {
  private tokens: AuthTokens | null = null;
  private info: SessionInfo | null = null;
  private listeners = new Set<Listener>();

  constructor() {
    const stored = readStored();
    if (stored) {
      this.tokens = stored.tokens;
      this.info = { school: stored.school, userId: claim(stored.tokens.access, "user_id"), persistent: true };
    }
  }

  getTokens() {
    return this.tokens;
  }

  /** Called by the shared API client on refresh and on forced sign-out (null). */
  setTokens(tokens: AuthTokens | null) {
    this.tokens = tokens;
    if (!tokens) {
      this.info = null;
      this.wipe();
    } else if (this.info?.persistent) {
      this.persist(tokens, this.info.school);
    }
    this.emit();
  }

  signIn(tokens: AuthTokens, school: string, persistent: boolean) {
    this.tokens = tokens;
    this.info = { school, userId: claim(tokens.access, "user_id"), persistent };
    if (persistent) this.persist(tokens, school);
    this.emit();
  }

  signOut() {
    this.setTokens(null);
  }

  getInfo() {
    return this.info;
  }

  subscribe = (fn: Listener) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  private persist(tokens: AuthTokens, school: string) {
    try {
      localStorage.setItem(KEY, JSON.stringify({ tokens, school } satisfies Stored));
    } catch {
      /* storage full or blocked — session simply stays in memory */
    }
  }

  private wipe() {
    try {
      localStorage.removeItem(KEY);
      for (const store of [localStorage, sessionStorage]) {
        for (const k of Object.keys(store)) if (k.startsWith("sms.parent.cache.")) store.removeItem(k);
      }
    } catch {
      /* ignore */
    }
  }

  private emit() {
    this.listeners.forEach((l) => l());
  }
}

export const session = new Session();

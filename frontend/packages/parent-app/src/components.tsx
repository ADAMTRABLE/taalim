import type { ReactNode } from "react";
import { go } from "./lib/router";
import { ago } from "./lib/format";

export function TopBar({ title, back }: { title: string; back?: string }) {
  return (
    <header className="bar">
      {back && <button onClick={() => go(back)} aria-label="Back">← Back</button>}
      <h1>{title}</h1>
    </header>
  );
}

/** One line telling the parent how fresh what they're reading is. */
export function Freshness({ updatedAt, refreshing, error }: { updatedAt: number | null; refreshing: boolean; error: string | null }) {
  if (!updatedAt) return null;
  return (
    <p className="muted" role="status" style={{ margin: "0 0 10px" }}>
      {error ? `Couldn't refresh. Showing what was saved ${ago(updatedAt)}.` : refreshing ? "Updating…" : `Updated ${ago(updatedAt)}`}
    </p>
  );
}

export const Pill = ({ value }: { value: string }) => <span className={`pill ${value}`}>{value.replace("_", " ")}</span>;

export const Screen = ({ children }: { children: ReactNode }) => <main className="wrap">{children}</main>;

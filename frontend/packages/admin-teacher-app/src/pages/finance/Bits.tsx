import { useState, type ReactNode } from "react";
import { errorMessage } from "../../lib/queries/util";
import { downloadFinance } from "../../lib/queries/finance";

export const today = () => new Date().toLocaleDateString("en-CA");
export const n = (v: number | null | undefined) => (v === null || v === undefined ? "—" : v.toLocaleString("en-US"));

/** "Excel" and "PDF" download links with their own busy and error state. */
export function Exports({ path, query, name }: { path: string; query: Record<string, string>; name: string }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const run = async (kind: "xlsx" | "pdf") => {
    setBusy(kind); setErr("");
    try { await downloadFinance(`${path}${kind}/`, query, `${name}.${kind}`); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(""); }
  };
  return (
    <span className="inline-flex items-center gap-3 text-sm">
      <button className="text-chalkboard underline" disabled={!!busy} onClick={() => run("xlsx")}>{busy === "xlsx" ? "Preparing…" : "Excel"}</button>
      <button className="text-chalkboard underline" disabled={!!busy} onClick={() => run("pdf")}>{busy === "pdf" ? "Preparing…" : "PDF"}</button>
      {err && <span role="alert" className="text-stamp text-xs">{err}</span>}
    </span>
  );
}

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: "bad" | "good" }) {
  return (
    <div className="rounded-sm border border-ink/10 bg-white/60 px-4 py-3">
      <p className="text-xs uppercase tracking-wide text-ink/50">{label}</p>
      <p className={`font-data text-xl ${tone === "bad" ? "text-stamp" : tone === "good" ? "text-chalkboard" : "text-ink"}`}>{value}</p>
    </div>
  );
}

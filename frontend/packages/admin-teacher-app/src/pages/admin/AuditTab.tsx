import { useState } from "react";
import { errorMessage } from "../../lib/queries/util";
import { downloadFinance } from "../../lib/queries/finance";
import { useAuditLog } from "../../lib/queries/admin";

export function AuditTab() {
  const [f, setF] = useState({ table: "", action: "", actor: "", from: "", to: "" });
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const query: Record<string, string> = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  const q = useAuditLog({ ...query, page: String(page) });
  const set = (k: string, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  const d = q.data;
  const pages = d ? Math.max(1, Math.ceil(d.total / d.page_size)) : 1;
  const sel = "border border-ink/20 px-2 py-1 bg-white text-sm";
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink/60 max-w-2xl">Every important change, with who made it and what it was before. Entries cannot be edited or removed.</p>
      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-xs">Area<select aria-label="Area" className={`${sel} block`} value={f.table} onChange={(e) => set("table", e.target.value)}><option value="">All</option>{d?.tables.map((t) => <option key={t}>{t}</option>)}</select></label>
        <label className="text-xs">Action<select aria-label="Action" className={`${sel} block`} value={f.action} onChange={(e) => set("action", e.target.value)}><option value="">All</option>{["create", "update", "delete", "reverse"].map((a) => <option key={a}>{a}</option>)}</select></label>
        <label className="text-xs">Who<select aria-label="Who" className={`${sel} block`} value={f.actor} onChange={(e) => set("actor", e.target.value)}><option value="">Anyone</option>{d?.actors.map((a) => <option key={a.id} value={a.id}>{a.username}</option>)}</select></label>
        <label className="text-xs">From<input aria-label="From" type="date" className={`${sel} block`} value={f.from} onChange={(e) => set("from", e.target.value)} /></label>
        <label className="text-xs">To<input aria-label="To" type="date" className={`${sel} block`} value={f.to} onChange={(e) => set("to", e.target.value)} /></label>
        <button className="underline text-sm text-chalkboard" onClick={async () => { setErr(""); try { await downloadFinance("/api/v1/admin/audit-log/xlsx/", query, "audit-log.xlsx"); } catch (e) { setErr(errorMessage(e)); } }}>Excel</button>
      </div>
      {(err || q.error) && <p role="alert" className="text-stamp text-sm">{err || errorMessage(q.error)}</p>}
      {q.isLoading ? <p className="text-ink/60">Loading…</p> : (
        <>
          <p className="text-xs text-ink/50">{d?.total ?? 0} entries</p>
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase text-ink/50 border-b border-ink/10"><th className="py-2">When</th><th>Who</th><th>Action</th><th>Area</th><th /></tr></thead>
            <tbody>
              {d?.results.map((r) => (
                <>
                  <tr key={r.id} className="border-b border-ink/5">
                    <td className="py-1.5 whitespace-nowrap">{new Date(r.when).toLocaleString()}</td><td>{r.actor}</td><td>{r.action}</td><td className="font-data">{r.table}</td>
                    <td className="text-right"><button className="underline" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide" : "Details"}</button></td>
                  </tr>
                  {open === r.id && (
                    <tr key={`${r.id}-d`}><td colSpan={5} className="bg-ink/5 p-3">
                      <div className="grid md:grid-cols-2 gap-3 text-xs font-data">
                        <div><p className="uppercase text-ink/50 mb-1">Before</p><pre className="whitespace-pre-wrap">{r.before ? JSON.stringify(r.before, null, 2) : "—"}</pre></div>
                        <div><p className="uppercase text-ink/50 mb-1">After</p><pre className="whitespace-pre-wrap">{r.after ? JSON.stringify(r.after, null, 2) : "—"}</pre></div>
                      </div>
                      <p className="text-xs text-ink/50 mt-2">Record {r.record_id}</p>
                    </td></tr>
                  )}
                </>
              ))}
            </tbody>
          </table>
          <div className="flex items-center gap-3 text-sm">
            <button className="underline disabled:opacity-40" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</button>
            <span>Page {page} of {pages}</span>
            <button className="underline disabled:opacity-40" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</button>
          </div>
        </>
      )}
    </div>
  );
}

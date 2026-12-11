import type { ReportData } from "../lib/queries/examReports";

/** Shows a report exactly as the PDF and Excel will print it: the same tables, the same notes, the same status. */
export function ReportPreview({ data }: { data: ReportData }) {
  const { meta } = data;
  const interim = meta.status === "interim";
  return (
    <div className="space-y-4">
      {meta.status_label && (
        <div role="status" className={`px-4 py-2 text-sm font-semibold rounded-sm border ${interim ? "bg-marigold/20 border-marigold text-ink" : "bg-white border-ink/20 text-ink"}`}>
          {meta.status_label}
        </div>
      )}
      {data.blocks.map((b, i) => (
        <section key={`${b.heading}-${i}`} className="bg-white border border-ink/10 rounded-sm p-4">
          <h3 className="font-display text-lg text-ink">{b.heading}</h3>
          {b.info.length > 0 && (
            <dl className="grid grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-1 text-xs text-ink/70 my-2">
              {b.info.map(([k, v]) => <div key={k}><dt className="uppercase tracking-wide text-ink/40">{k}</dt><dd>{v || "—"}</dd></div>)}
            </dl>
          )}
          {b.tables.map((t, ti) => (
            <div key={ti} className="overflow-x-auto mt-3">
              {t.title && <p className="text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1">{t.title}</p>}
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs uppercase text-ink/50 border-b border-ink/10">
                  {t.headers.map((h, hi) => <th key={hi} className={`px-2 py-2 ${t.right.includes(hi) ? "text-right" : ""}`}>{h}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-ink/5">
                  {t.rows.map((r, ri) => (
                    <tr key={ri}>{r.map((c, ci) => <td key={ci} className={`px-2 py-1.5 whitespace-pre-line ${t.right.includes(ci) ? "text-right font-data" : ""} ${["Pending", "Not held", "Excused"].includes(c) ? "text-ink/40 italic" : ""}`}>{c}</td>)}</tr>
                  ))}
                  {t.rows.length === 0 && <tr><td className="px-2 py-4 text-center text-ink/40" colSpan={t.headers.length}>No results.</td></tr>}
                </tbody>
              </table>
            </div>
          ))}
          {b.summary.length > 0 && (
            <dl className="grid grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-1 text-sm mt-3">
              {b.summary.map(([k, v]) => <div key={k}><dt className="text-xs uppercase tracking-wide text-ink/40">{k}</dt><dd className="font-data">{v}</dd></div>)}
            </dl>
          )}
          {b.comments.map(([k, v]) => <p key={k} className="text-sm mt-3"><span className="text-xs uppercase tracking-wide text-ink/40 block">{k}</span>{v || <span className="text-ink/30">(blank line on the printed report)</span>}</p>)}
        </section>
      ))}
      {meta.notes.length > 0 && <ul className="text-xs text-ink/60 space-y-1 list-disc pl-5">{meta.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </div>
  );
}

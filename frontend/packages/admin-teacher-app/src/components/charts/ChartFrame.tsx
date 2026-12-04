import type { ReactNode } from "react";

/** Title + chart + an always-available table view (the accessible alternative, and the relief for low-contrast hues). */
export function ChartFrame({ title, subtitle, table, children, empty }: {
  title: string; subtitle?: string; children: ReactNode; empty?: string;
  table: { headers: string[]; rows: (string | number)[][] };
}) {
  return (
    <figure className="bg-white/70 border border-ink/10 rounded-sm shadow-sm p-6 m-0">
      <figcaption className="mb-4">
        <div className="font-display text-lg text-ink">{title}</div>
        {subtitle && <div className="text-xs text-ink/50 mt-0.5">{subtitle}</div>}
      </figcaption>
      {empty ? <p className="text-sm text-ink/40 py-6">{empty}</p> : children}
      {!empty && (
        <details className="mt-4 text-xs text-ink/60">
          <summary className="cursor-pointer select-none">View as table</summary>
          <table className="w-full mt-2">
            <thead><tr className="text-left uppercase tracking-wide text-ink/40">{table.headers.map((h) => <th key={h} className="py-1 pr-4 font-semibold">{h}</th>)}</tr></thead>
            <tbody>{table.rows.map((r, i) => <tr key={i} className="border-t border-ink/5">{r.map((c, j) => <td key={j} className="py-1 pr-4 font-data">{c}</td>)}</tr>)}</tbody>
          </table>
        </details>
      )}
    </figure>
  );
}

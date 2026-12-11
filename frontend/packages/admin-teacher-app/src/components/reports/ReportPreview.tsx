import { Card } from "../ui/Card";
import type { ReportTable } from "../../lib/queries/resultsReports";

/** Shows a results report exactly as it will print: the text comes from the server, the same text the PDF uses. */
export function ReportPreview({ table }: { table: ReportTable }) {
  const interim = table.status === "INTERIM";
  const right = (i: number) => i > 0 && table.grid.rows.every((r) => /^[\d.,/%—\-\s()]+$/.test(r[i] ?? "") || /\d/.test(r[i] ?? ""));
  return (
    <Card className="p-0 overflow-hidden" aria-label="Report preview">
      <div className="px-5 py-4 border-b border-ink/10">
        <h3 className="font-display text-lg text-ink" data-testid="report-title">{table.title}</h3>
        <p className="text-sm text-ink/60">{table.context.academic_year} · {table.context.term}{table.context.set ? ` · ${table.context.set}` : ""}</p>
        <span data-testid="report-status" className={`inline-block mt-2 px-2 py-0.5 text-xs font-semibold rounded-sm ${interim ? "bg-stamp/15 text-stamp" : "bg-chalkboard/10 text-chalkboard"}`}>
          {interim ? "INTERIM (PROVISIONAL)" : table.status === "EXAM SET RESULT" ? "EXAMINATION SET" : "FINAL"}
        </span>
        {table.status_note && <p role="status" className="text-sm mt-2 text-ink/80">{table.status_note}</p>}
      </div>
      {table.grid.rows.length === 0 ? (
        <p className="px-5 py-6 text-sm text-ink/60">No results are recorded for this selection.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" aria-label="Results">
            <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              {table.grid.header.map((h, i) => <th key={i} className={`px-3 py-2 ${right(i) ? "text-right" : ""}`}>{h}</th>)}
            </tr></thead>
            <tbody>
              {table.grid.rows.map((r, ri) => (
                <tr key={ri} className="border-b border-ink/5">
                  {r.map((c, ci) => <td key={ci} className={`px-3 py-2 ${right(ci) ? "text-right font-data" : ""}`}>{c}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="px-5 py-3 text-xs text-ink/60 space-y-1">
        {table.notes.map((n, i) => <p key={i}>{n}</p>)}
      </div>
    </Card>
  );
}

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { PupilPicker } from "../components/PupilPicker";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { canSee } from "../lib/roles";
import { useSubjects, useTerms } from "../lib/queries/academics";
import { useClassOptions } from "../lib/classOptions";
import { errorMessage } from "../lib/queries/util";
import { formatUGX } from "../lib/money";
import { downloadCsv, toCsv } from "../lib/csv";
import { REPORTS, type Col, type Params, type ReportDef } from "../lib/reportDefs";

const today = () => new Date().toLocaleDateString("en-CA");
const monthStart = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1).toLocaleDateString("en-CA"); };
const CATEGORIES = ["Academic", "Attendance", "Finance", "Administration"] as const;

function cell(col: Col, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (col.kind === "ugx") return formatUGX(Number(value));
  if (col.kind === "pct") return `${value}%`;
  if (col.kind === "num") return String(Number(value));
  return String(value).replace(/_/g, " ");
}

export function ReportsPage() {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const available = useMemo(() => REPORTS.filter((r) => canSee(role, r.roles)), [role]);
  const [key, setKey] = useState("");
  const def = available.find((r) => r.key === key) ?? available[0];

  const terms = useTerms();
  const subjects = useSubjects();
  const { options: classOptions } = useClassOptions();
  const [term, setTerm] = useState("");
  const [classKey, setClassKey] = useState("");
  const [subject, setSubject] = useState("");
  const [date, setDate] = useState(today());
  const [start, setStart] = useState(monthStart());
  const [end, setEnd] = useState(today());
  const [pupil, setPupil] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    if (!term && terms.data?.length) setTerm((terms.data.find((t) => t.is_current) ?? terms.data[0]).id);
  }, [terms.data, term]);

  const cls = classOptions.find((o) => o.value === classKey);
  const params: Params = { term, stream: cls?.stream, classLevel: cls?.classLevel, subject, date, start, end, pupil, status };
  const have: Record<string, boolean> = { term: Boolean(term), subject: Boolean(subject), date: Boolean(date), range: Boolean(start && end), pupil: Boolean(pupil), class: true, status: true };
  const ready = def ? def.required.every((k) => have[k]) : false;

  const result = useQuery({
    queryKey: ["report-page", def?.key, def?.params.map((k) => JSON.stringify(k === "class" ? [params.stream, params.classLevel] : k === "range" ? [start, end] : params[k as keyof Params])).join("|")],
    enabled: Boolean(def) && ready,
    queryFn: () => def!.run(params),
  });

  if (!def) return <AppShell><h1 className="font-display text-3xl text-ink mb-2">Reports</h1><p className="text-sm text-ink/60">Your role doesn’t have access to any reports.</p></AppShell>;
  const rows = result.data?.rows ?? [];

  function exportCsv() {
    downloadCsv(`${def.key}-${today()}.csv`, toCsv(def.columns.map((c) => c.label), rows.map((r) => def.columns.map((c) => r[c.key]))));
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Reports</h1>
      <p className="text-ink/60 text-sm mb-6">Pick a report, set its filters, and download it as a spreadsheet-ready CSV.</p>

      <div className="grid grid-cols-1 md:grid-cols-[14rem_1fr] gap-8">
        <nav aria-label="Reports" className="space-y-5">
          {CATEGORIES.map((cat) => {
            const items = available.filter((r) => r.category === cat);
            if (!items.length) return null;
            return (
              <div key={cat}>
                <div className="text-xs font-semibold uppercase tracking-wide text-ink/40 mb-1.5">{cat}</div>
                <ul className="m-0 p-0 list-none space-y-0.5">
                  {items.map((r) => (
                    <li key={r.key}>
                      <button
                        onClick={() => setKey(r.key)} aria-current={r.key === def.key ? "page" : undefined}
                        className={`w-full text-left text-sm px-3 py-1.5 rounded-sm border-l-2 transition-colors ${r.key === def.key ? "border-marigold bg-white/60 text-ink font-semibold" : "border-transparent text-ink/70 hover:text-ink hover:bg-white/40"}`}
                      >{r.label}</button>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </nav>

        <section>
          <h2 className="font-display text-xl text-ink">{def.label}</h2>
          <p className="text-sm text-ink/60 mb-4">{def.description}</p>

          {def.params.length > 0 && (
            <Card className="mb-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {def.params.includes("term") && (
                  <SelectField label="Term" id="rp-term" value={term} onChange={setTerm} placeholder={def.required.includes("term") ? undefined : "All terms"}
                    options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
                )}
                {def.params.includes("class") && (
                  <SelectField label="Class" id="rp-class" value={classKey} onChange={setClassKey} placeholder="All classes"
                    options={classOptions.map((o) => ({ value: o.value, label: o.label }))} />
                )}
                {def.params.includes("subject") && (
                  <SelectField label="Subject" id="rp-subject" value={subject} onChange={setSubject} placeholder="Choose…"
                    options={(subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
                )}
                {def.params.includes("date") && <TextField label="Date" id="rp-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />}
                {def.params.includes("range") && (<>
                  <TextField label="From" id="rp-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
                  <TextField label="To" id="rp-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
                </>)}
                {def.params.includes("pupil") && <PupilPicker id="rp-pupil" value={pupil} onChange={setPupil} />}
                {def.params.includes("status") && (
                  <SelectField label="Status" id="rp-status" value={status} onChange={setStatus} placeholder="Any status"
                    options={["submitted", "reviewed", "accepted", "rejected"].map((s) => ({ value: s, label: s }))} />
                )}
              </div>
            </Card>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <p className="text-sm text-ink/60" aria-live="polite">
              {!ready ? "Choose the filters above to run this report." : result.isLoading ? "Running…" : result.error ? "" : `${rows.length} row${rows.length === 1 ? "" : "s"}${result.data?.summary ? ` · ${result.data.summary}` : ""}`}
            </p>
            <Button variant="secondary" onClick={exportCsv} disabled={rows.length === 0}>Download CSV</Button>
          </div>
          {result.error && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(result.error)}</p>}

          <Card className="p-0 overflow-x-auto">
            <ReportTable def={def} rows={rows} />
          </Card>
        </section>
      </div>
    </AppShell>
  );
}

function ReportTable({ def, rows }: { def: ReportDef; rows: Record<string, unknown>[] }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
          {def.columns.map((c) => <th key={c.key} className={`px-5 py-3 font-semibold ${c.kind === "ugx" || c.kind === "num" || c.kind === "pct" ? "text-right" : ""}`}>{c.label}</th>)}
        </tr>
      </thead>
      <tbody className="divide-y divide-ink/5">
        {rows.map((r, i) => (
          <tr key={i}>
            {def.columns.map((c) => {
              const numeric = c.kind === "ugx" || c.kind === "num" || c.kind === "pct";
              return (
                <td key={c.key} className={`px-5 py-2.5 ${numeric ? "text-right font-data" : ""} ${c.key === "status" || c.key === "grade_label" ? "capitalize" : ""}`}>
                  {c.kind === "pct" && r[c.key] !== null && r[c.key] !== undefined ? (
                    <span className="inline-flex items-center gap-2 justify-end">
                      <span className="w-16 h-1.5 bg-ink/10 rounded-sm overflow-hidden" aria-hidden><span className="block h-full" style={{ width: `${Math.min(Number(r[c.key]), 100)}%`, background: "var(--viz-single)" }} /></span>
                      {cell(c, r[c.key])}
                    </span>
                  ) : cell(c, r[c.key])}
                </td>
              );
            })}
          </tr>
        ))}
        {rows.length === 0 && <tr><td colSpan={def.columns.length} className="px-5 py-8 text-center text-ink/40">No rows to show.</td></tr>}
      </tbody>
    </table>
  );
}

import { useEffect, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField } from "../components/ui/Field";
import { useClassOptions } from "../lib/classOptions";
import { useTerms } from "../lib/queries/academics";
import { downloadAnalysis, downloadTranscript, useAnalysis } from "../lib/queries/analysis";
import { errorMessage } from "../lib/queries/util";

type Tab = "sheet" | "subjects" | "highlights";

export function AnalysisPage() {
  const terms = useTerms(); const { options } = useClassOptions();
  const [termId, setTermId] = useState(""); const [classKey, setClassKey] = useState(""); const [tab, setTab] = useState<Tab>("sheet");
  const [err, setErr] = useState("");
  useEffect(() => { if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, termId]);
  const cls = options.find((o) => o.value === classKey);
  const stream = cls?.stream; const level = cls?.stream ? undefined : cls?.classLevel;
  const data = useAnalysis(termId, stream, level);
  const guard = (p: Promise<void>) => { setErr(""); p.catch((e) => setErr(errorMessage(e))); };
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Results analysis</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">See how a class did: every pupil’s marks and position, how each subject went, who is doing best, who improved, and who needs support.</p>
      <div className="max-w-6xl space-y-4">
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
            <SelectField label="Term" id="an-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
            <SelectField label="Class" id="an-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
            <Button type="button" variant="secondary" disabled={!data.data} onClick={() => guard(downloadAnalysis(termId, "xlsx", stream, level))}>Download Excel</Button>
            <Button type="button" variant="secondary" disabled={!data.data} onClick={() => guard(downloadAnalysis(termId, "pdf", stream, level))}>Download PDF</Button>
          </div>
          {(err || data.isError) && <p role="alert" className="text-sm text-stamp mt-2">{err || errorMessage(data.error)}</p>}
        </Card>
        {data.data && (
          <>
            <div role="tablist" className="flex gap-2">
              {([["sheet", "Mark sheet"], ["subjects", "Subjects"], ["highlights", "Top and improved"]] as [Tab, string][]).map(([k, l]) => (
                <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`px-4 py-2 text-sm rounded-sm border ${tab === k ? "bg-ink text-white border-ink" : "border-ink/20 text-ink"}`}>{l}</button>
              ))}
            </div>
            {tab === "sheet" && (
              <Card className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs uppercase text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Pos.</th><th>Pupil</th>{data.data.sheet.subjects.map((s) => <th key={s} className="px-2 text-right">{s}</th>)}<th className="px-2 text-right">Average</th><th /></tr></thead>
                  <tbody className="divide-y divide-ink/5">
                    {data.data.sheet.pupils.map((p) => (
                      <tr key={p.pupil}>
                        <td className="px-4 py-2 font-data">{p.position ?? "—"}</td><td className="py-2">{p.name}</td>
                        {data.data!.sheet.subjects.map((s) => <td key={s} className="px-2 text-right font-data">{p.marks[s]?.score ?? "—"}{p.marks[s]?.grade && <span className="text-ink/40 ml-1 text-xs">{p.marks[s].grade}</span>}</td>)}
                        <td className="px-2 text-right font-data font-semibold">{p.average ?? "—"}</td>
                        <td className="pr-4 text-right"><button type="button" className="text-xs underline text-ink/70" aria-label={`Transcript for ${p.name}`} onClick={() => guard(downloadTranscript(p.pupil, p.name))}>Transcript</button></td>
                      </tr>
                    ))}
                    {data.data.sheet.pupils.length === 0 && <tr><td className="px-4 py-6 text-center text-ink/40" colSpan={20}>No pupils in this class.</td></tr>}
                  </tbody>
                </table>
              </Card>
            )}
            {tab === "subjects" && (
              <Card className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs uppercase text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Subject</th><th className="text-right">Pupils</th><th className="text-right">Mean</th><th className="text-right">Median</th><th className="text-right">Highest</th><th className="text-right">Lowest</th><th className="text-right">Pass rate</th><th className="px-4">Grades</th></tr></thead>
                  <tbody className="divide-y divide-ink/5">
                    {data.data.subjects.map((s) => (
                      <tr key={s.subject}><td className="px-4 py-2 font-medium">{s.subject}</td><td className="text-right font-data">{s.pupils}</td><td className="text-right font-data">{s.mean}</td><td className="text-right font-data">{s.median}</td><td className="text-right font-data">{s.highest}</td><td className="text-right font-data">{s.lowest}</td>
                        <td className="text-right font-data">{s.pass_rate}% <span className="text-xs text-ink/40">(≥{s.pass_mark})</span></td>
                        <td className="px-4 text-xs text-ink/70">{Object.entries(s.distribution).sort().map(([g, n]) => `${g}: ${n}`).join("  ·  ")}</td></tr>
                    ))}
                    {data.data.subjects.length === 0 && <tr><td className="px-4 py-6 text-center text-ink/40" colSpan={8}>No results for this class and term yet.</td></tr>}
                  </tbody>
                </table>
              </Card>
            )}
            {tab === "highlights" && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <List title="Top pupils" rows={data.data.highlights.top.map((p) => [p.name, String(p.average)])} />
                <List title={`Most improved${data.data.highlights.previous_term ? ` since ${data.data.highlights.previous_term}` : ""}`} rows={data.data.highlights.improved.map((p) => [p.name, `${p.before} → ${p.after} (+${p.change})`])} empty="No earlier results to compare with." />
                <List title="Needing support" rows={data.data.highlights.needs_support.map((p) => [p.name, String(p.average)])} />
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}

function List({ title, rows, empty = "Nothing to show yet." }: { title: string; rows: string[][]; empty?: string }) {
  return (
    <Card>
      <h2 className="font-semibold text-ink mb-2">{title}</h2>
      {rows.length === 0 ? <p className="text-sm text-ink/50">{empty}</p> : <ol className="space-y-1 text-sm">{rows.map(([a, b], i) => <li key={i} className="flex justify-between gap-3"><span>{i + 1}. {a}</span><span className="font-data text-ink/70">{b}</span></li>)}</ol>}
    </Card>
  );
}

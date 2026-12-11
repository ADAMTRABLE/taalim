import { useMemo, useState } from "react";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField } from "../components/ui/Field";
import { AppShell } from "../components/layout/AppShell";
import { ReportPreview } from "../components/reports/ReportPreview";
import { useTerms } from "../lib/queries/academics";
import { useSubjects } from "../lib/queries/academics";
import { useRoster } from "../lib/queries/roster";
import { useClassOptions } from "../lib/classOptions";
import { downloadReport, useLayoutOptions, useReportLayouts, useReportPreview, type ReportParams, type ReportScope, type ReportView } from "../lib/queries/resultsReports";
import { errorMessage } from "../lib/queries/util";

const SCOPES: { value: ReportScope; label: string }[] = [
  { value: "pupil", label: "One pupil" },
  { value: "stream", label: "Stream broadsheet" },
  { value: "class", label: "Class broadsheet" },
  { value: "consolidated", label: "Whole class, stream by stream" },
];

/**
 * Results > Results reports. Print an exam set (one pupil, a stream, a class), or the term result as it stands: the interim
 * "visitation day" report included. Every figure comes from the school's result scheme; nothing here is calculated again.
 */
export function ResultsReportsPage() {
  const terms = useTerms();
  const subjects = useSubjects();
  const options = useLayoutOptions();
  const layouts = useReportLayouts();
  const { options: classes } = useClassOptions();

  const [view, setView] = useState<ReportView>("set");
  const [scope, setScope] = useState<ReportScope>("class");
  const [termChoice, setTermChoice] = useState("");
  const [classKey, setClassKey] = useState("");
  const [pupil, setPupil] = useState("");
  const [setType, setSetType] = useState("");
  const [subject, setSubject] = useState("");
  const [layout, setLayout] = useState("");
  const [msg, setMsg] = useState("");

  const termId = termChoice || (terms.data?.find((t) => t.is_current) ?? terms.data?.[0])?.id || "";
  const cls = classes.find((o) => o.value === classKey);
  const roster = useRoster({ stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel });
  const examSets = (options.data?.set_types ?? []).filter((t) => t.kind === "exam" || view === "set");

  // The class choice for a stream scope must be a stream; consolidated needs the class level.
  const params: ReportParams | null = useMemo(() => {
    if (!termId || !cls) return null;
    if (view === "set" && !setType) return null;
    if (scope === "pupil" && !pupil) return null;
    if (scope === "stream" && !cls.stream) return null;
    const p: ReportParams = { view, scope, term: termId, ...(view === "set" ? { set_type: setType } : {}), ...(subject ? { subject } : {}), ...(layout ? { layout } : {}) };
    if (scope === "pupil") p.pupil = pupil;
    else if (scope === "stream") p.stream = cls.stream;
    else p.class_level = cls.classLevel;
    return p;
  }, [termId, cls, view, scope, pupil, setType, subject, layout]);

  const preview = useReportPreview(params);
  const file = (ext: string) => `${(preview.data?.title ?? "results").replace(/[^a-z0-9]+/gi, "-").toLowerCase()}.${ext}`;
  async function download(kind: "pdf" | "xlsx") {
    if (!params) return;
    setMsg("");
    try { await downloadReport(params, kind, file(kind)); } catch (e) { setMsg(errorMessage(e)); }
  }
  const classHint = scope === "stream" && cls && !cls.stream ? "This class has no streams. Choose “Class broadsheet”." : "";

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Results reports</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">Print an examination set, a class or stream broadsheet, or the term result so far (for a visitation day). Every figure comes from the school's result scheme.</p>
      <div className="max-w-5xl space-y-4">
        <div role="tablist" aria-label="What to print" className="flex gap-2">
          {([["set", "Exam-set results"], ["term", "Term and visitation day results"]] as [ReportView, string][]).map(([v, label]) => (
            <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)} className={`px-3 py-1.5 text-sm rounded-sm border ${view === v ? "bg-ink text-white border-ink" : "border-ink/20 text-ink"}`}>{label}</button>
          ))}
        </div>

        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <SelectField label="Term" id="rr-term" value={termId} onChange={setTermChoice} options={(terms.data ?? []).map((t) => ({ value: t.id, label: `${t.name}` }))} />
            <SelectField label="Report" id="rr-scope" value={scope} onChange={(v) => { setScope(v as ReportScope); setPupil(""); }} options={SCOPES} />
            <SelectField label="Class" id="rr-class" value={classKey} onChange={(v) => { setClassKey(v); setPupil(""); }} placeholder="Choose a class…" options={classes.map((o) => ({ value: o.value, label: o.label }))} />
            {scope === "pupil" && (
              <SelectField label="Pupil" id="rr-pupil" value={pupil} onChange={setPupil} placeholder="Choose a pupil…" options={(roster.data ?? []).map((p) => ({ value: p.id, label: `${p.first_name} ${p.last_name}` }))} />
            )}
            {view === "set" && (
              <SelectField label="Examination set" id="rr-set" value={setType} onChange={setSetType} placeholder="Choose…" options={examSets.map((t) => ({ value: t.id, label: t.name }))} />
            )}
            {view === "term" && (
              <SelectField label="Report layout" id="rr-layout" value={layout} onChange={setLayout} placeholder="Standard (every set)"
                options={(layouts.data ?? []).filter((l) => l.is_active).map((l) => ({ value: l.id, label: l.name }))} />
            )}
            <SelectField label="Subject (optional)" id="rr-subject" value={subject} onChange={setSubject} placeholder="All subjects" options={(subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
          </div>
          {classHint && <p className="text-sm text-ink/60 mt-3">{classHint}</p>}
          {view === "term" && <p className="text-xs text-ink/50 mt-3">A layout that shows only some sets, or a term with sets still being marked, prints as INTERIM and says which sets are not counted yet.</p>}
        </Card>

        {!params && <p className="text-sm text-ink/60">Choose the term, class{view === "set" ? ", examination set" : ""}{scope === "pupil" ? " and pupil" : ""} to see the report.</p>}
        {params && preview.isLoading && <p className="text-sm text-ink/50">Preparing the report…</p>}
        {params && preview.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(preview.error)}</p>}
        {preview.data && params && (
          <>
            <div className="flex flex-wrap gap-3">
              <Button onClick={() => download("pdf")}>Download PDF</Button>
              <Button variant="secondary" onClick={() => download("xlsx")}>Download Excel</Button>
              {msg && <span role="alert" className="text-sm text-stamp self-center">{msg}</span>}
            </div>
            <ReportPreview table={preview.data} />
          </>
        )}
      </div>
    </AppShell>
  );
}

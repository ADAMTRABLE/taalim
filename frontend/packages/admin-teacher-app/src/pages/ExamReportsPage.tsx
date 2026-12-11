import { useEffect, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField } from "../components/ui/Field";
import { ReportPreview } from "../components/ReportPreview";
import { useClassOptions } from "../lib/classOptions";
import { useSubjects, useTerms } from "../lib/queries/academics";
import { useRoster } from "../lib/queries/roster";
import { errorMessage } from "../lib/queries/util";
import { downloadExamReport, reportQuery, useReportLayouts, useReportOptions, useReportPreview, type ReportParams } from "../lib/queries/examReports";

/** One screen, three entries in the menu: each preset only chooses sensible starting answers. */
export type Preset = "set" | "broadsheet" | "visitation";
const COPY: Record<Preset, { title: string; intro: string; reports: string[]; report: string; kind: string }> = {
  set: { title: "Individual exam-set results", intro: "Print one exam set (Continuous, Beginning, Midterm, End of term…) for a pupil, a whole class, or as a broadsheet. Each subject shows the raw mark, percentage, weight and weighted contribution.", reports: ["pupil", "class", "stream", "consolidated"], report: "pupil", kind: "individual" },
  broadsheet: { title: "Class broadsheets", intro: "Every pupil against every subject, for a class, one stream, or all streams of a class together.", reports: ["class", "stream", "consolidated"], report: "class", kind: "broadsheet" },
  visitation: { title: "Visitation day reports", intro: "Interim results for parents before the term is finished. Unfinished exam sets are never counted as zero (unless your result scheme says so) and the report is clearly marked INTERIM.", reports: ["pupil", "class", "stream"], report: "pupil", kind: "visitation" },
};

export function ExamReportsPage({ preset }: { preset: Preset }) {
  const copy = COPY[preset];
  const terms = useTerms(); const { options: classes } = useClassOptions(); const subjects = useSubjects();
  const opts = useReportOptions(); const layouts = useReportLayouts();
  const [termId, setTermId] = useState(""); const [classKey, setClassKey] = useState(""); const [report, setReport] = useState(copy.report);
  const [pupil, setPupil] = useState(""); const [setType, setSetType] = useState(""); const [subject, setSubject] = useState(""); const [layout, setLayout] = useState("");
  const [query, setQuery] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);

  useEffect(() => { if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, termId]);
  useEffect(() => { setReport(copy.report); setQuery(""); setLayout(""); setSetType(""); setPupil(""); }, [preset, copy.report]);
  // Start from the starter layout of this kind, if the school has made one.
  useEffect(() => {
    if (layout) return;
    const found = (layouts.data ?? []).find((l) => l.is_active && l.kind === copy.kind);
    if (found) setLayout(found.id);
  }, [layouts.data, copy.kind, layout]);

  const cls = classes.find((o) => o.value === classKey);
  const roster = useRoster({ stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel });
  const params: ReportParams | null = termId && cls ? {
    term: termId, report, setType: setType || undefined, subject: subject || undefined, layout: layout || undefined,
    stream: report === "stream" || report === "pupil" ? cls.stream : undefined,
    classLevel: report === "stream" ? undefined : cls.classLevel, pupil: report === "pupil" ? pupil || undefined : undefined,
  } : null;
  const needsStream = report === "stream" && cls && !cls.stream;
  const ready = Boolean(params) && !needsStream && (preset !== "set" || Boolean(setType));
  const preview = useReportPreview(query);

  async function download(fmt: "pdf" | "xlsx") {
    if (!params) return;
    setErr(""); setBusy(true);
    try { await downloadExamReport(params, fmt); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">{copy.title}</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">{copy.intro}</p>
      <div className="max-w-6xl space-y-4">
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <SelectField label="Term" id="er-term" value={termId} onChange={(v) => { setTermId(v); setQuery(""); }} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
            <SelectField label="Class" id="er-class" value={classKey} onChange={(v) => { setClassKey(v); setPupil(""); setQuery(""); }} placeholder="Choose a class…" options={classes.map((o) => ({ value: o.value, label: o.label }))} />
            <SelectField label="Report format" id="er-format" value={report} onChange={(v) => { setReport(v); setQuery(""); }} options={(opts.data?.reports ?? []).filter((r) => copy.reports.includes(r.key)).map((r) => ({ value: r.key, label: r.label }))} />
            <SelectField label={preset === "set" ? "Exam set" : "Exam set (optional)"} id="er-set" value={setType} onChange={(v) => { setSetType(v); setQuery(""); }}
              placeholder={preset === "set" ? "Choose an exam set…" : "All sets in the term scheme"} options={(opts.data?.set_types ?? []).map((t) => ({ value: t.id, label: t.name }))} />
            <SelectField label="Subject (optional)" id="er-subject" value={subject} onChange={(v) => { setSubject(v); setQuery(""); }} placeholder="All subjects" options={(subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
            <SelectField label="Layout" id="er-layout" value={layout} onChange={(v) => { setLayout(v); setQuery(""); }} placeholder="Standard layout" options={(layouts.data ?? []).filter((l) => l.is_active).map((l) => ({ value: l.id, label: l.name }))} />
            {report === "pupil" && cls && (
              <SelectField label="Pupil (optional)" id="er-pupil" value={pupil} onChange={(v) => { setPupil(v); setQuery(""); }} placeholder="Every pupil in the class"
                options={(roster.data ?? []).map((p) => ({ value: p.id, label: `${p.first_name} ${p.last_name}` }))} />
            )}
          </div>
          <div className="flex flex-wrap gap-3 mt-4">
            <Button type="button" disabled={!ready} onClick={() => params && setQuery(reportQuery(params))}>Preview</Button>
            <Button type="button" variant="secondary" disabled={!ready || busy} onClick={() => download("pdf")}>Download PDF</Button>
            <Button type="button" variant="secondary" disabled={!ready || busy} onClick={() => download("xlsx")}>Download Excel</Button>
          </div>
          {needsStream && <p className="text-xs text-ink/60 mt-2">A stream broadsheet needs a stream. Pick one from the class list.</p>}
          {preset === "set" && !setType && <p className="text-xs text-ink/50 mt-2">Choose which exam set to print.</p>}
          {(err || preview.isError) && <p role="alert" className="text-sm text-stamp mt-2">{err || errorMessage(preview.error)}</p>}
        </Card>
        {preview.isFetching && <p className="text-sm text-ink/50" role="status">Preparing the preview…</p>}
        {preview.data && !preview.isFetching && <ReportPreview data={preview.data} />}
      </div>
    </AppShell>
  );
}

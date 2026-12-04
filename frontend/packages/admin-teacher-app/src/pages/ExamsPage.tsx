import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useClassLevels, useTerms } from "../lib/queries/academics";
import { useExamSetTypes } from "../lib/queries/resultSchemes";
import { useGeneratePapers, useReadiness, useSetupStatus } from "../lib/queries/examFlow";
import { useClassSubjectSummary } from "../lib/queries/classSubjects";
import { useAdvanceSession, useAssessmentTypes, useCreateSession, useSaveType, useSessionModeration, useSessions, type ExamSession, type SessionStatus } from "../lib/queries/exams";
import { errorMessage } from "../lib/queries/util";

const LABEL: Record<SessionStatus, string> = { draft: "Draft", marks_open: "Marks open", closed: "Marking closed", moderated: "Moderated" };
const NEXT: Record<SessionStatus, { to: SessionStatus; label: string; reopen?: boolean }[]> = {
  draft: [{ to: "marks_open", label: "Open marks" }],
  marks_open: [{ to: "closed", label: "Close marking" }],
  closed: [{ to: "moderated", label: "Mark as moderated" }, { to: "marks_open", label: "Reopen marks", reopen: true }],
  moderated: [{ to: "closed", label: "Reopen moderation", reopen: true }],
};

export function ExamsPage() {
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Exam setup</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">Choose the kinds of assessment your school uses, then run each exam session through its steps: open marks, close marking, moderate. Report cards can only be published once a session is moderated.</p>
      <SetupGuide />
      <div className="max-w-4xl space-y-8">
        <TypesSection />
        <SessionsSection />
      </div>
    </AppShell>
  );
}

/** The order to work in, with what is already done. The first three are decided once; the rest repeat every term. */
function SetupGuide() {
  const status = useSetupStatus();
  const terms = useTerms();
  const current = terms.data?.find((t) => t.is_current) ?? terms.data?.[0];
  const sessions = useSessions(current?.id ?? "");
  const st = status.data;
  const withScale = st ? st.grading.levels.filter((l) => l.scope === "level").length : 0;
  const steps: { done: boolean; title: string; hint: string; to?: string }[] = [
    { done: !!st?.components.done && !!st?.components.has_continuous, title: "1. What counts toward the term result", hint: st ? (st.components.has_continuous ? "Continuous assessment and exam sets are set." : "Add continuous assessment next to the exam sets.") : "Continuous assessment and the exam sets (Beginning, Midterm, End).", to: "/result-schemes" },
    { done: !!st?.scheme.done && !st?.scheme.legacy_weights, title: "2. How much each part counts", hint: st?.scheme.legacy_weights ? "No result scheme yet: each teacher's own weights still decide results." : "One result scheme sets every weight.", to: "/result-schemes" },
    { done: !!st?.grading.done, title: "3. Grading for each class level", hint: st ? `${withScale} of ${st.grading.levels.length} levels have their own scale.` : "Which grades each class level uses.", to: "/grading" },
    { done: (sessions.data?.some((x) => x.assessment_count > 0)) ?? false, title: "4. Create the exam event, then generate its papers", hint: "Open an event below and use Generate papers." },
    { done: false, title: "5. Teachers enter marks and submit their sheets", hint: "On the Marks page. A sheet needs every pupil marked, absent or excused." },
    { done: false, title: "6. Close the event, then moderate", hint: "Closing waits for the sheets. Report cards publish once moderated." },
  ];
  const next = steps.findIndex((x) => !x.done);
  return (
    <ol className="max-w-5xl grid grid-cols-1 md:grid-cols-3 gap-3 mb-8" aria-label="Exam setup order">
      {steps.map((x, i) => (
        <li key={x.title} className={`border rounded-sm p-3 text-sm ${x.done ? "border-chalkboard-light/50 bg-chalkboard/5" : i === next ? "border-marigold" : "border-ink/15"}`}>
          <div className="font-semibold">{x.done ? "✓ " : ""}{x.to ? <Link className="underline underline-offset-2" to={x.to}>{x.title}</Link> : x.title}</div>
          <div className="text-ink/60 text-xs mt-1">{x.hint}</div>
        </li>
      ))}
    </ol>
  );
}

function TypesSection() {
  const types = useAssessmentTypes();
  const save = useSaveType();
  const [name, setName] = useState("");
  const [category, setCategory] = useState("continuous");
  function add(e: FormEvent) {
    e.preventDefault(); save.reset();
    save.mutate({ name, category: category as "continuous" | "exam" }, { onSuccess: () => setName("") });
  }
  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-1">Kinds of assessment</h2>
      <p className="text-ink/50 text-sm mb-3">“Continuous” marks count towards the continuous part of the term mark; “Exam” marks count towards the exam part.</p>
      <Card>
        <form onSubmit={add} className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end" aria-label="New kind of assessment">
          <TextField label="Name" id="ty-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Activity of integration" required />
          <SelectField label="Counts as" id="ty-cat" value={category} onChange={setCategory} options={[{ value: "continuous", label: "Continuous assessment" }, { value: "exam", label: "Exam" }]} />
          <Button type="submit" disabled={save.isPending}>Add kind</Button>
        </form>
        {save.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(save.error)}</p>}
        <ul className="mt-4 divide-y divide-ink/10">
          {types.data?.map((t) => (
            <li key={t.id} className="py-2 flex items-center justify-between gap-3 text-sm">
              <span><span className={`font-medium ${t.is_active ? "text-ink" : "text-ink/40 line-through"}`}>{t.name}</span> <span className="text-ink/50">· {t.category === "exam" ? "Exam" : "Continuous"}</span></span>
              <button type="button" className="underline text-ink/70" onClick={() => save.mutate({ id: t.id, is_active: !t.is_active })}>{t.is_active ? "Stop using" : "Use again"}</button>
            </li>
          ))}
          {types.data?.length === 0 && <li className="py-2 text-sm text-ink/50">None yet. Add the kinds your school uses, for example Activity, Test, Project, End of term exam.</li>}
        </ul>
      </Card>
    </section>
  );
}

function SessionsSection() {
  const terms = useTerms();
  const [termId, setTermId] = useState("");
  useEffect(() => { if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, termId]);
  const sessions = useSessions(termId);
  const kinds = useAssessmentTypes();
  const noKinds = kinds.isSuccess && !(kinds.data ?? []).some((t) => t.is_active);
  const create = useCreateSession();
  const setTypes = useExamSetTypes();
  const examSets = (setTypes.data ?? []).filter((t) => t.is_active && t.kind === "exam");
  const [name, setName] = useState("");
  const [setTypeId, setSetTypeId] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  function add(e: FormEvent) {
    e.preventDefault(); create.reset();
    create.mutate({ term: termId, name, set_type: setTypeId || null }, { onSuccess: () => setName("") });
  }
  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-1">Exam events</h2>
      <p className="text-ink/50 text-sm mb-3">An exam event is one exam period for the whole school, for example “Mid term 2026”. Choose which exam set it is, then generate its papers: one per subject for each class you pick.</p>
      <Card className="mb-4">
        <form onSubmit={add} className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end" aria-label="New exam session">
          <SelectField label="Term" id="se-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <TextField label="Event name" id="se-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mid term 2026" required />
          <SelectField label="Exam set" id="se-set" value={setTypeId} onChange={setSetTypeId} placeholder="Choose…" options={examSets.map((t) => ({ value: t.id, label: t.name }))} />
          <Button type="submit" disabled={create.isPending || !termId || noKinds}>Create event</Button>
        </form>
        {noKinds && <p className="text-sm text-ink/60 mt-2">Add at least one kind of assessment above first.</p>}
        {!setTypeId && examSets.length > 0 && <p className="text-sm text-ink/60 mt-2">Choose the exam set: marks only count toward the term result when the event is tied to one.</p>}
        {create.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(create.error)}</p>}
      </Card>
      <div className="space-y-3">
        {sessions.data?.map((s) => <SessionCard key={s.id} s={s} open={open === s.id} onToggle={() => setOpen(open === s.id ? null : s.id)} />)}
        {sessions.data?.length === 0 && <p className="text-sm text-ink/50">No exam sessions for this term yet.</p>}
      </div>
    </section>
  );
}

function SessionCard({ s, open, onToggle }: { s: ExamSession; open: boolean; onToggle: () => void }) {
  const advance = useAdvanceSession();
  const report = useSessionModeration(open ? s.id : null);
  const [msg, setMsg] = useState("");
  const ready = useReadiness(open ? s.id : null);
  const [showPapers, setShowPapers] = useState(false);
  function go(to: SessionStatus, reopen?: boolean) {
    setMsg("");
    let reason = "";
    if (reopen) { reason = window.prompt("Why is this being reopened?") ?? ""; if (!reason.trim()) return; }
    advance.mutate({ id: s.id, to, reason }, {
      onError: (e) => {
        const text = errorMessage(e);
        if (to === "closed" && /not submitted/i.test(text)) {
          // Closing waits for the mark sheets; the head may still close with a reason.
          const why = window.prompt(`${text}\n\nClose anyway? Give a reason, or cancel to wait for the sheets.`) ?? "";
          if (why.trim()) { advance.mutate({ id: s.id, to, reason: why, allow_incomplete: true }, { onError: (e2) => setMsg(errorMessage(e2)) }); return; }
        }
        setMsg(text);
      },
    });
  }
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" className="text-left" onClick={onToggle} aria-expanded={open}>
          <span className="font-semibold text-ink">{s.name}</span>
          <span className="ml-3 text-sm text-ink/60">{s.assessment_count} paper{s.assessment_count === 1 ? "" : "s"}{s.set_type_name ? ` · ${s.set_type_name}` : ""}</span>
        </button>
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide px-2 py-1 rounded-sm bg-ink/5 text-ink/70" data-testid="session-status">{LABEL[s.status]}</span>
          {NEXT[s.status].map((n) => <Button key={n.to} type="button" variant={n.reopen ? "secondary" : "primary"} disabled={advance.isPending} onClick={() => go(n.to, n.reopen)}>{n.label}</Button>)}
        </div>
      </div>
      {msg && <p role="alert" className="text-sm text-stamp mt-2">{msg}</p>}
      {open && (
        <div className="mt-4">
          {s.set_type_kind === "exam" && (s.status === "draft" || s.status === "marks_open") && (
            <div className="mb-4">
              <Button type="button" variant="secondary" onClick={() => setShowPapers((x) => !x)}>{showPapers ? "Hide" : "Generate papers"}</Button>
              {showPapers && <GeneratePapers sessionId={s.id} termId={s.term} onDone={() => setShowPapers(false)} />}
            </div>
          )}
          {s.set_type_kind !== "exam" && s.set_type_kind !== "continuous" && <p className="text-sm text-stamp mb-3">This event is not tied to an exam set, so its marks would not count toward a term result.</p>}
          {ready.data && ready.data.papers > 0 && (
            <div className="mb-4 text-sm" data-testid="readiness">
              <p><strong>{ready.data.submitted} of {ready.data.papers}</strong> mark sheets handed in.</p>
              {ready.data.waiting.length > 0 && (
                <ul className="mt-1 list-disc pl-5 text-ink/70">
                  {ready.data.waiting.slice(0, 12).map((w) => <li key={w.assessment}>{w.class_level}{w.stream ? ` ${w.stream}` : ""} · {w.subject}: {w.marked}/{w.pupils} marked</li>)}
                  {ready.data.waiting.length > 12 && <li>and {ready.data.waiting.length - 12} more</li>}
                </ul>
              )}
            </div>
          )}
          <h3 className="text-sm font-semibold text-ink mb-2">Checks before moderating</h3>
          {report.isLoading && <p className="text-sm text-ink/50">Checking…</p>}
          {report.data?.assessments.length === 0 && <p className="text-sm text-ink/50">No assessments in this session yet.</p>}
          <ul className="space-y-3">
            {report.data?.assessments.map((a) => (
              <li key={a.assessment} className="border border-ink/10 rounded-sm p-3 text-sm">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-medium">{a.subject}: {a.name}</span>
                  <span className="text-ink/60 font-data text-xs">{a.entered}/{a.pupils} entered · {a.absent} absent · {a.excused} excused{a.mean_percent !== null && ` · average ${a.mean_percent}%`}{a.lowest_percent !== null && ` · ${a.lowest_percent}–${a.highest_percent}%`}</span>
                </div>
                {a.flags.length === 0 ? <p className="text-chalkboard-light mt-1">No problems found.</p> : <ul className="mt-1 list-disc pl-5 text-stamp">{a.flags.map((f) => <li key={f}>{f}</li>)}</ul>}
                {a.outliers.length > 0 && <p className="mt-1 text-ink/70">Look at: {a.outliers.map((o) => `${o.pupil} (${o.score}, ${o.note})`).join("; ")}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

/** Pick the class levels and the maximum mark; one paper per subject is made for each. Safe to repeat. */
function GeneratePapers({ sessionId, termId, onDone }: { sessionId: string; termId: string; onDone: () => void }) {
  const levels = useClassLevels();
  const terms = useTerms();
  const yearId = terms.data?.find((t) => t.id === termId)?.academic_year ?? "";
  const subjectCounts = useClassSubjectSummary(yearId);
  const countOf = (id: string) => subjectCounts.data?.class_levels.find((c) => c.id === id)?.assigned;
  const gen = useGeneratePapers();
  const [picked, setPicked] = useState<string[]>([]);
  const [max, setMax] = useState("100");
  const [result, setResult] = useState("");
  const [missing, setMissing] = useState<string[]>([]);
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  function run(e: FormEvent) {
    e.preventDefault(); setResult(""); setMissing([]); gen.reset();
    gen.mutate({ id: sessionId, class_levels: picked, max_score: Number(max) }, {
      onSuccess: (r) => {
        setResult(`${r.created} paper${r.created === 1 ? "" : "s"} created, ${r.skipped} already there.`);
        setMissing(r.levels_without_subjects);
        if (r.created > 0 && r.levels_without_subjects.length === 0) onDone();
      },
    });
  }
  return (
    <form onSubmit={run} className="mt-3 border border-ink/10 rounded-sm p-3 space-y-3" aria-label="Generate papers">
      <fieldset>
        <legend className="text-sm font-medium text-ink mb-1">Class levels taking this exam</legend>
        <div className="flex flex-wrap gap-3">
          {(levels.data ?? []).map((l) => (
            <label key={l.id} className="text-sm flex items-center gap-1"><input type="checkbox" checked={picked.includes(l.id)} onChange={() => toggle(l.id)} /> {l.name}
              {countOf(l.id) !== undefined && <span className={countOf(l.id) === 0 ? "text-stamp text-xs" : "text-ink/50 text-xs"}>({countOf(l.id) === 0 ? "no subjects" : `${countOf(l.id)} subjects`})</span>}</label>
          ))}
        </div>
      </fieldset>
      {picked.some((id) => countOf(id) === 0) && (
        <p role="status" className="text-sm text-stamp">Some of the classes you ticked have no subjects, so no papers can be made for them. <Link className="underline" to="/setup#subjects-per-class">Set subjects per class in Setup</Link>, then come back.</p>
      )}
      <TextField label="Each paper is out of" id={`gp-max-${sessionId}`} type="number" min={1} value={max} onChange={(e) => setMax(e.target.value)} required />
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={gen.isPending || picked.length === 0}>{gen.isPending ? "Generating…" : "Generate papers"}</Button>
        {result && <span role="status" className="text-sm">{result}</span>}
        {missing.length > 0 && <span role="alert" className="text-sm text-stamp">No subjects are set for {missing.join(", ")}. <Link className="underline" to="/setup#subjects-per-class">Set subjects per class</Link>, then generate again.</span>}
        {gen.isError && <span role="alert" className="text-sm text-stamp">{errorMessage(gen.error)}</span>}
      </div>
    </form>
  );
}

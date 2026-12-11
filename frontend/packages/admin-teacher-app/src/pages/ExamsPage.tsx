import { useEffect, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useTerms } from "../lib/queries/academics";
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
      <div className="max-w-4xl space-y-8">
        <TypesSection />
        <SessionsSection />
      </div>
    </AppShell>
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
  const create = useCreateSession();
  const [name, setName] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  function add(e: FormEvent) {
    e.preventDefault(); create.reset();
    create.mutate({ term: termId, name }, { onSuccess: () => setName("") });
  }
  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-1">Exam sessions</h2>
      <p className="text-ink/50 text-sm mb-3">A session groups the assessments of one exam period, for example “Mid term” or “End of term”. Add assessments to it from the Marks page.</p>
      <Card className="mb-4">
        <form onSubmit={add} className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end" aria-label="New exam session">
          <SelectField label="Term" id="se-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <TextField label="Session name" id="se-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mid term" required />
          <Button type="submit" disabled={create.isPending || !termId}>Create session</Button>
        </form>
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
  function go(to: SessionStatus, reopen?: boolean) {
    setMsg("");
    let reason = "";
    if (reopen) { reason = window.prompt("Why is this being reopened?") ?? ""; if (!reason.trim()) return; }
    advance.mutate({ id: s.id, to, reason }, { onError: (e) => setMsg(errorMessage(e)) });
  }
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" className="text-left" onClick={onToggle} aria-expanded={open}>
          <span className="font-semibold text-ink">{s.name}</span>
          <span className="ml-3 text-sm text-ink/60">{s.assessment_count} assessment{s.assessment_count === 1 ? "" : "s"}</span>
        </button>
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide px-2 py-1 rounded-sm bg-ink/5 text-ink/70" data-testid="session-status">{LABEL[s.status]}</span>
          {NEXT[s.status].map((n) => <Button key={n.to} type="button" variant={n.reopen ? "secondary" : "primary"} disabled={advance.isPending} onClick={() => go(n.to, n.reopen)}>{n.label}</Button>)}
        </div>
      </div>
      {msg && <p role="alert" className="text-sm text-stamp mt-2">{msg}</p>}
      {open && (
        <div className="mt-4">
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

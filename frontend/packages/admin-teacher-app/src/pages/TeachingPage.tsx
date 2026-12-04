import { useEffect, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField } from "../components/ui/Field";
import { useClassOptions } from "../lib/classOptions";
import { useSubjects, useTerms } from "../lib/queries/academics";
import { errorMessage } from "../lib/queries/util";
import { useAssign, useCopyAssignments, useMatrix, useTeachers, useToggleClassTeacher, useUnassign, useWorkload } from "../lib/queries/teaching";

export function TeachingPage() {
  const terms = useTerms();
  const [termId, setTermId] = useState("");
  const [tab, setTab] = useState<"coverage" | "teachers">("coverage");
  useEffect(() => { if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, termId]);
  const matrix = useMatrix(termId); const load = useWorkload(termId);
  const [prefill, setPrefill] = useState<{ cls?: string; subject?: string }>({});
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Teaching assignments</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">Decide who teaches what, for each term. A teacher can only enter marks and take attendance for the classes assigned here. Each subject in a class has one teacher, and each class has one class teacher.</p>
      <div className="space-y-4">
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <SelectField label="Term" id="tp-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
            <div className="md:col-span-2 text-sm text-ink/70" aria-live="polite">
              {matrix.data && (<>
                <span className={matrix.data.total_gaps ? "text-stamp font-semibold" : "text-chalkboard-light font-semibold"}>{matrix.data.total_gaps} subject{matrix.data.total_gaps === 1 ? "" : "s"} without a teacher</span>
                {" · "}
                <span className={matrix.data.classes_without_class_teacher ? "text-stamp font-semibold" : "text-chalkboard-light font-semibold"}>{matrix.data.classes_without_class_teacher} class{matrix.data.classes_without_class_teacher === 1 ? "" : "es"} without a class teacher</span>
              </>)}
            </div>
          </div>
        </Card>
        <AssignForm termId={termId} prefill={prefill} />
        <div className="flex gap-2" role="tablist">
          {(["coverage", "teachers"] as const).map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
              className={`px-4 py-2 text-sm rounded-sm border ${tab === t ? "bg-chalkboard text-manila border-chalkboard" : "border-ink/20 text-ink"}`}>{t === "coverage" ? "Class coverage" : "Teacher workload"}</button>
          ))}
        </div>
        {tab === "coverage" && <Coverage matrix={matrix.data} error={matrix.error} onPick={(cls, subject) => { setPrefill({ cls, subject }); window.scrollTo({ top: 0, behavior: "smooth" }); }} />}
        {tab === "teachers" && <Workloads rows={load.data} error={load.error} />}
        <CopyFrom termId={termId} />
      </div>
    </AppShell>
  );
}

function AssignForm({ termId, prefill }: { termId: string; prefill: { cls?: string; subject?: string } }) {
  const teachers = useTeachers(); const subjects = useSubjects(); const { options } = useClassOptions();
  const assign = useAssign();
  const [staff, setStaff] = useState(""); const [subject, setSubject] = useState(""); const [cls, setCls] = useState(""); const [ct, setCt] = useState(false);
  useEffect(() => { if (prefill.cls) setCls(prefill.cls); if (prefill.subject) setSubject(prefill.subject); }, [prefill]);
  const picked = options.find((o) => o.value === cls);
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!picked) return;
    assign.mutate({ staff, subject, term: termId, is_class_teacher: ct, ...(picked.stream ? { stream: picked.stream } : { class_level: picked.classLevel }) },
      { onSuccess: () => { setCt(false); setSubject(""); } });
  }
  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-3">Assign a teacher</h2>
      <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
        <SelectField label="Teacher" id="as-staff" value={staff} onChange={setStaff} required placeholder="Choose…" options={(teachers.data ?? []).map((t) => ({ value: t.id, label: `${t.first_name} ${t.last_name}` }))} />
        <SelectField label="Subject" id="as-subject" value={subject} onChange={setSubject} required placeholder="Choose…" options={(subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
        <SelectField label="Class" id="as-class" value={cls} onChange={setCls} required placeholder="Choose…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ct} onChange={(e) => setCt(e.target.checked)} /> Class teacher</label>
          <Button type="submit" disabled={assign.isPending || !termId}>{assign.isPending ? "Assigning…" : "Assign"}</Button>
        </div>
      </form>
      {assign.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(assign.error)}</p>}
      {assign.isSuccess && <p className="text-sm text-chalkboard-light mt-2" role="status">Assigned ✓</p>}
    </Card>
  );
}

function Coverage({ matrix, error, onPick }: { matrix?: ReturnType<typeof useMatrix>["data"]; error: unknown; onPick: (cls: string, subject: string) => void }) {
  const unassign = useUnassign(); const toggle = useToggleClassTeacher();
  if (error) return <p role="alert" className="text-sm text-stamp">{errorMessage(error)}</p>;
  if (!matrix) return <p className="text-sm text-ink/50">Loading…</p>;
  if (!matrix.rows.length) return <p className="text-sm text-ink/50">No classes set up for this term’s academic year yet.</p>;
  return (
    <Card className="p-0 overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
          <th className="px-4 py-3 font-semibold">Class</th><th className="px-4 py-3 font-semibold">Class teacher</th>
          {matrix.subjects.map((s) => <th key={s.id} className="px-4 py-3 font-semibold">{s.name}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-ink/5">
          {matrix.rows.map((r) => {
            const key = r.stream_id ? `stream:${r.stream_id}` : `level:${r.class_level_id}`;
            return (
              <tr key={key}>
                <th scope="row" className="px-4 py-3 text-left font-semibold">{r.label}</th>
                <td className={`px-4 py-3 ${r.class_teacher ? "" : "text-stamp"}`}>{r.class_teacher ?? "None"}</td>
                {matrix.subjects.map((s) => {
                  const c = r.cells[s.id];
                  if (c && c.applicable === false) return <td key={s.id} className="px-4 py-3 text-ink/20">—</td>;
                  if (!c) return <td key={s.id} className="px-4 py-3"><button className="text-stamp underline underline-offset-2" aria-label={`Assign ${s.name} in ${r.label}`} onClick={() => onPick(key, s.id)}>Unassigned</button></td>;
                  return (
                    <td key={s.id} className="px-4 py-3">
                      <span>{c.staff_name}</span>
                      <button className="ml-2 text-ink/40 hover:text-stamp" aria-label={`Remove ${c.staff_name} from ${s.name} in ${r.label}`} disabled={unassign.isPending}
                        onClick={() => { if (window.confirm(`Remove ${c.staff_name} from ${s.name} in ${r.label}? Marks already entered are kept.`)) unassign.mutate(c.assignment_id!); }}>×</button>
                      {r.class_teacher !== c.staff_name && (
                        <button className="ml-1 text-xs text-ink/40 hover:text-chalkboard" title="Make class teacher" aria-label={`Make ${c.staff_name} class teacher of ${r.label}`} disabled={toggle.isPending}
                          onClick={() => toggle.mutate({ id: c.assignment_id!, is_class_teacher: true })}>★</button>
                      )}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      {(unassign.isError || toggle.isError) && <p role="alert" className="text-sm text-stamp p-3">{errorMessage(unassign.error ?? toggle.error)}</p>}
    </Card>
  );
}

function Workloads({ rows, error }: { rows?: ReturnType<typeof useWorkload>["data"]; error: unknown }) {
  if (error) return <p role="alert" className="text-sm text-stamp">{errorMessage(error)}</p>;
  if (!rows) return <p className="text-sm text-ink/50">Loading…</p>;
  return (
    <Card className="p-0 overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
          <th className="px-4 py-3 font-semibold">Teacher</th><th className="px-4 py-3 font-semibold">Classes</th><th className="px-4 py-3 font-semibold">Subjects</th>
          <th className="px-4 py-3 font-semibold">Pupils</th><th className="px-4 py-3 font-semibold">Periods/week</th><th className="px-4 py-3 font-semibold">Teaches</th>
        </tr></thead>
        <tbody className="divide-y divide-ink/5">
          {rows.map((w) => (
            <tr key={w.staff_id}>
              <td className="px-4 py-3">{w.staff_name} <span className="text-xs text-ink/40 font-data">{w.staff_number}</span>{w.class_teacher_of.length > 0 && <div className="text-xs text-chalkboard-light">Class teacher: {w.class_teacher_of.join(", ")}</div>}</td>
              <td className="px-4 py-3 font-data">{w.classes}</td><td className="px-4 py-3 font-data">{w.subjects}</td><td className="px-4 py-3 font-data">{w.pupils}</td><td className="px-4 py-3 font-data">{w.periods_per_week}</td>
              <td className="px-4 py-3 text-ink/70">{w.assignments.length ? w.assignments.map((a) => `${a.subject} (${a.class_label})`).join(", ") : <span className="text-ink/40">Nothing assigned</span>}</td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-center text-ink/40">No teaching staff yet.</td></tr>}
        </tbody>
      </table>
    </Card>
  );
}

function CopyFrom({ termId }: { termId: string }) {
  const terms = useTerms(); const copy = useCopyAssignments();
  const [from, setFrom] = useState("");
  const others = (terms.data ?? []).filter((t) => t.id !== termId);
  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-1">Copy from another term</h2>
      <p className="text-sm text-ink/60 mb-3">Starts this term from an earlier one. Anything that no longer fits (a teacher on leave, a class that does not exist) is skipped and listed below; nothing existing is overwritten.</p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-64"><SelectField label="Copy from" id="cp-from" value={from} onChange={setFrom} placeholder="Choose a term…" options={others.map((t) => ({ value: t.id, label: t.name }))} /></div>
        <Button variant="secondary" disabled={!from || !termId || copy.isPending} onClick={() => copy.mutate({ from_term: from, to_term: termId })}>{copy.isPending ? "Copying…" : "Copy assignments"}</Button>
      </div>
      {copy.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(copy.error)}</p>}
      {copy.data && (
        <div className="mt-3 text-sm" role="status">
          <p className="text-chalkboard-light font-semibold">{copy.data.copied} copied, {copy.data.skipped.length} skipped.</p>
          {copy.data.skipped.length > 0 && <ul className="list-disc pl-5 text-ink/70 mt-1">{copy.data.skipped.map((s) => <li key={s}>{s}</li>)}</ul>}
        </div>
      )}
    </Card>
  );
}

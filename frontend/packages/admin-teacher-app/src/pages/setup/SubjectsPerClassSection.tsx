import { useEffect, useMemo, useRef, useState } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField } from "../../components/ui/Field";
import { useAcademicYears } from "../../lib/queries/academics";
import { useBulkAssign, useBulkRemove, useClassSubjectSummary, type BulkResult, type ClassSubjectSummary } from "../../lib/queries/classSubjects";
import { errorMessage } from "../../lib/queries/util";
import {
  MODES, STATUS_LABEL, assignedSet, bulkBody, describePreview, missingChoice, pairKey,
  type Action, type Mode,
} from "../../lib/subjectAssignment";

type View = "summary" | "bulk" | "matrix";

/**
 * Setup > Subjects per class. Which subjects each class takes in an academic year. Exam paper generation, mark entry and
 * results all read this, so it is set here once, in bulk, instead of class by class.
 */
export function SubjectsPerClassSection() {
  const years = useAcademicYears();
  const [yearChoice, setYearChoice] = useState("");
  const year = yearChoice || (years.data?.find((y) => y.is_current) ?? years.data?.[0])?.id || "";
  const summary = useClassSubjectSummary(year);
  const [view, setView] = useState<View>("summary");
  const [focus, setFocus] = useState<string | null>(null);   // a class being managed one by one
  const data = summary.data;
  const closed = data?.academic_year.status === "closed";
  const top = useRef<HTMLElement>(null);
  // Arriving from the Exams page (/setup#subjects-per-class): scroll to this section.
  useEffect(() => { if (window.location.hash === "#subjects-per-class") top.current?.scrollIntoView(); }, []);

  return (
    <section id="subjects-per-class" ref={top} aria-label="Subjects per class">
      <h2 className="font-display text-xl font-medium text-ink mb-1">6. Subjects per class</h2>
      <p className="text-ink/60 text-sm mb-4 max-w-3xl">
        Which subjects each class takes this year. Exam papers, mark entry and results are built from this list, so set it before generating papers. Adding never removes anything that is already there.
      </p>

      <div className="max-w-xs mb-4">
        <SelectField label="Academic year" id="spc-year" value={year} onChange={(v) => { setYearChoice(v); setFocus(null); }} placeholder="Choose…"
          options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name + (y.is_current ? " (current)" : "") }))} />
      </div>

      {!year && <p className="text-sm text-ink/60">Create an academic year first (section 1).</p>}
      {summary.isLoading && year && <p className="text-sm text-ink/50">Loading…</p>}
      {summary.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(summary.error)}</p>}

      {data && (
        <>
          {closed && <p role="status" className="text-sm text-stamp mb-3">{data.academic_year.name} is closed. Its subjects are history and cannot be changed.</p>}
          {data.totals.subjects === 0 && <p className="text-sm text-ink/60 mb-3">No subjects yet. Add them in section 4 first.</p>}
          {data.totals.class_levels === 0 && <p className="text-sm text-ink/60 mb-3">No classes yet. Add them in section 3 first.</p>}

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
            <Tile label="Classes" value={data.totals.class_levels} />
            <Tile label="Subjects" value={data.totals.subjects} />
            <Tile label="Assignments" value={data.totals.assignments} />
            <Tile label="Classes without subjects" value={data.classes_without_subjects.length} bad={data.classes_without_subjects.length > 0} />
          </div>
          {data.unassigned_subjects.length > 0 && (
            <p className="text-sm text-ink/70 mb-4" data-testid="unassigned">Taken by no class yet: {data.unassigned_subjects.map((s) => s.name).join(", ")}.</p>
          )}

          <div role="tablist" aria-label="Ways to assign" className="flex gap-2 mb-4">
            {([["summary", "Summary"], ["bulk", "Bulk assignment"], ["matrix", "Class and subject grid"]] as [View, string][]).map(([v, label]) => (
              <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}
                className={`px-3 py-1.5 text-sm rounded-sm border ${view === v ? "bg-ink text-white border-ink" : "border-ink/20 text-ink"}`}>{label}</button>
            ))}
          </div>

          {view === "summary" && <SummaryTable data={data} onManage={(id) => setFocus(id)} />}
          {view === "bulk" && <BulkView data={data} year={year} disabled={closed} />}
          {view === "matrix" && <MatrixView data={data} year={year} disabled={closed} />}
          {focus && <ClassPanel data={data} classId={focus} year={year} disabled={closed} onClose={() => setFocus(null)} />}
        </>
      )}
    </section>
  );
}

function Tile({ label, value, bad }: { label: string; value: number; bad?: boolean }) {
  return (
    <div className="bg-white/70 border border-ink/10 rounded-sm px-4 py-3">
      <div className={`font-display text-2xl ${bad ? "text-stamp" : "text-ink"}`}>{value}</div>
      <div className="text-xs text-ink/60">{label}</div>
    </div>
  );
}

// ---- Summary -------------------------------------------------------------------------------------------------

function SummaryTable({ data, onManage }: { data: ClassSubjectSummary; onManage: (id: string) => void }) {
  if (data.class_levels.length === 0) return null;
  return (
    <Card className="p-0 overflow-hidden">
      <table className="w-full text-sm" aria-label="Subjects assigned per class">
        <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
          <th className="px-4 py-2">Class</th><th>Assigned subjects</th><th>Status</th><th className="text-right pr-4">Manage</th>
        </tr></thead>
        <tbody>
          {data.class_levels.map((c) => (
            <tr key={c.id} className="border-b border-ink/5">
              <td className="px-4 py-2 font-semibold">{c.name}</td>
              <td className="font-data">{c.assigned} of {data.totals.subjects}</td>
              <td className={c.status === "none" ? "text-stamp" : "text-chalkboard"}>{STATUS_LABEL[c.status]}</td>
              <td className="text-right pr-4"><Button variant="secondary" onClick={() => onManage(c.id)} aria-label={`Manage ${c.name}`}>Manage</Button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

// ---- Bulk assignment -------------------------------------------------------------------------------------------

function toggle(list: string[], id: string): string[] {
  return list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
}

function BulkView({ data, year, disabled }: { data: ClassSubjectSummary; year: string; disabled: boolean }) {
  const assign = useBulkAssign();
  const remove = useBulkRemove();
  const [action, setAction] = useState<Action>("assign");
  const [mode, setMode] = useState<Mode>("subject_all_classes");
  const [subjects, setSubjects] = useState<string[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [preview, setPreview] = useState<BulkResult | null>(null);
  const [done, setDone] = useState("");
  const run = action === "assign" ? assign : remove;
  const choice = { subjects, classes };
  const missing = missingChoice(mode, choice);
  const single = mode === "subject_all_classes" || mode === "all_subjects_class";

  // Any change of choice makes an old preview wrong.
  useEffect(() => { setPreview(null); setDone(""); }, [action, mode, subjects, classes, year]);

  function pickSubject(id: string) { setSubjects(mode === "subject_all_classes" ? [id] : toggle(subjects, id)); }
  function pickClass(id: string) { setClasses(mode === "all_subjects_class" ? [id] : toggle(classes, id)); }

  function showPreview() {
    run.reset();
    run.mutate(bulkBody(mode, choice, year, true), { onSuccess: setPreview });
  }
  function confirm() {
    run.mutate(bulkBody(mode, choice, year, false), {
      onSuccess: (r) => {
        setPreview(null);
        setDone(action === "assign" ? `Added ${r.created ?? 0}; ${r.already_assigned ?? 0} were already there.` : `Removed ${r.removed ?? 0}.`);
      },
    });
  }

  const showSubjects = mode !== "all_subjects_class" && mode !== "all_all";
  const showClasses = mode !== "subject_all_classes" && mode !== "all_all";
  return (
    <Card>
      <div className="flex flex-wrap gap-6 mb-4">
        <fieldset>
          <legend className="text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1">What to do</legend>
          {(["assign", "remove"] as Action[]).map((a) => (
            <label key={a} className="mr-4 text-sm"><input type="radio" name="spc-action" checked={action === a} onChange={() => setAction(a)} disabled={disabled} /> {a === "assign" ? "Assign" : "Remove"}</label>
          ))}
        </fieldset>
        <fieldset>
          <legend className="text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1">How</legend>
          {MODES.map((m) => (
            <label key={m.value} className="block text-sm"><input type="radio" name="spc-mode" checked={mode === m.value} onChange={() => { setMode(m.value); setSubjects([]); setClasses([]); }} disabled={disabled} /> {m.label}</label>
          ))}
          <p className="text-xs text-ink/50 mt-1">{MODES.find((m) => m.value === mode)?.hint}</p>
        </fieldset>
      </div>

      <div className="grid md:grid-cols-2 gap-6 mb-4">
        {showSubjects && (
          <fieldset>
            <legend className="text-sm font-medium text-ink mb-1">Subject{single ? "" : "s"}</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {data.subjects.map((s) => (
                <label key={s.id} className="text-sm"><input type={single ? "radio" : "checkbox"} name="spc-subject" checked={subjects.includes(s.id)} onChange={() => pickSubject(s.id)} disabled={disabled} /> {s.name}</label>
              ))}
            </div>
            {!single && (
              <div className="mt-2 text-xs"><button type="button" className="underline mr-3" onClick={() => setSubjects(data.subjects.map((s) => s.id))}>Select all</button><button type="button" className="underline" onClick={() => setSubjects([])}>Clear selection</button></div>
            )}
          </fieldset>
        )}
        {showClasses && (
          <fieldset>
            <legend className="text-sm font-medium text-ink mb-1">Class{single ? "" : "es"}</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {data.class_levels.map((c) => (
                <label key={c.id} className="text-sm"><input type={single ? "radio" : "checkbox"} name="spc-class" checked={classes.includes(c.id)} onChange={() => pickClass(c.id)} disabled={disabled} /> {c.name}</label>
              ))}
            </div>
            {!single && (
              <div className="mt-2 text-xs"><button type="button" className="underline mr-3" onClick={() => setClasses(data.class_levels.map((c) => c.id))}>Select all</button><button type="button" className="underline" onClick={() => setClasses([])}>Clear selection</button></div>
            )}
          </fieldset>
        )}
      </div>

      {!preview && (
        <div className="flex items-center gap-3">
          <Button type="button" disabled={disabled || !!missing || run.isPending} onClick={showPreview}>{run.isPending ? "Checking…" : "Preview"}</Button>
          {missing && <span className="text-sm text-ink/60">{missing}</span>}
        </div>
      )}
      {preview && (
        <div role="status" className="rounded-sm border border-marigold/50 bg-marigold/10 p-3 text-sm" data-testid="bulk-preview">
          <p className="mb-1"><b>{action === "assign" ? "Assign" : "Remove"}</b> {preview.subject_names?.length === data.subjects.length && data.subjects.length > 1 ? "all subjects" : (preview.subject_names ?? []).join(", ")} {action === "assign" ? "to" : "from"} {preview.classes?.length === data.class_levels.length && data.class_levels.length > 1 ? "all classes" : (preview.classes ?? []).join(", ")}.</p>
          <p className="mb-3">{describePreview(action, preview)}{mode === "all_all" && action === "assign" ? " This can create many assignments." : ""}</p>
          <div className="flex gap-3">
            <Button type="button" disabled={run.isPending || (action === "assign" ? (preview.created ?? 0) === 0 : (preview.removed ?? 0) === 0)} onClick={confirm}>{run.isPending ? "Saving…" : action === "assign" ? "Confirm and assign" : "Confirm and remove"}</Button>
            <Button type="button" variant="secondary" onClick={() => setPreview(null)}>Cancel</Button>
          </div>
        </div>
      )}
      {run.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(run.error)}</p>}
      {done && <p role="status" className="text-sm text-chalkboard mt-3">{done}</p>}
    </Card>
  );
}

// ---- Matrix --------------------------------------------------------------------------------------------------

function MatrixView({ data, year, disabled }: { data: ClassSubjectSummary; year: string; disabled: boolean }) {
  const assign = useBulkAssign();
  const remove = useBulkRemove();
  const on = useMemo(() => assignedSet(data.assignments), [data.assignments]);
  const busy = assign.isPending || remove.isPending;
  const err = assign.error ?? remove.error;

  const put = (classes: string[], subjects: string[]) => { if (classes.length && subjects.length) assign.mutate({ academic_year: year, class_levels: classes, subjects }); };
  const drop = (classes: string[], subjects: string[]) => { if (classes.length && subjects.length) remove.mutate({ academic_year: year, class_levels: classes, subjects }); };
  const allClasses = data.class_levels.map((c) => c.id);
  const allSubjects = data.subjects.map((s) => s.id);

  if (!data.class_levels.length || !data.subjects.length) return <p className="text-sm text-ink/60">Add classes and subjects first.</p>;
  return (
    <Card className="p-0 overflow-hidden">
      <div className="overflow-x-auto">
        <table className="text-sm" aria-label="Class and subject grid">
          <thead>
            <tr className="text-left text-xs text-ink/60 border-b border-ink/10">
              <th className="px-4 py-2">Class</th>
              {data.subjects.map((s) => (
                <th key={s.id} className="px-2 py-2 text-center font-semibold">
                  <div>{s.name}</div>
                  {!disabled && <div className="font-normal"><button type="button" className="underline mr-1" disabled={busy} onClick={() => put(allClasses, [s.id])} aria-label={`Give ${s.name} to all classes`}>all</button><button type="button" className="underline" disabled={busy} onClick={() => drop(allClasses, [s.id])} aria-label={`Clear ${s.name} from all classes`}>clear</button></div>}
                </th>
              ))}
              {!disabled && <th className="px-3 text-xs text-ink/50">Whole row</th>}
            </tr>
          </thead>
          <tbody>
            {data.class_levels.map((c) => (
              <tr key={c.id} className="border-b border-ink/5">
                <th scope="row" className="px-4 py-2 text-left">{c.name}</th>
                {data.subjects.map((s) => {
                  const checked = on.has(pairKey(c.id, s.id));
                  return (
                    <td key={s.id} className={`text-center ${checked ? "bg-chalkboard/10" : ""}`}>
                      <input type="checkbox" checked={checked} disabled={disabled || busy} aria-label={`${c.name} ${s.name}`}
                        onChange={() => (checked ? drop([c.id], [s.id]) : put([c.id], [s.id]))} />
                    </td>
                  );
                })}
                {!disabled && (
                  <td className="px-3 text-xs whitespace-nowrap">
                    <button type="button" className="underline mr-2" disabled={busy} onClick={() => put([c.id], allSubjects)} aria-label={`Give ${c.name} every subject`}>all</button>
                    <button type="button" className="underline" disabled={busy} onClick={() => drop([c.id], allSubjects)} aria-label={`Clear ${c.name}`}>clear</button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {err && <p role="alert" className="text-sm text-stamp p-3">{errorMessage(err)}</p>}
    </Card>
  );
}

// ---- One class ----------------------------------------------------------------------------------------------

function ClassPanel({ data, classId, year, disabled, onClose }: { data: ClassSubjectSummary; classId: string; year: string; disabled: boolean; onClose: () => void }) {
  const assign = useBulkAssign();
  const remove = useBulkRemove();
  const cls = data.class_levels.find((c) => c.id === classId);
  if (!cls) return null;
  const mine = new Set(cls.subjects);
  const assigned = data.subjects.filter((s) => mine.has(s.id));
  const available = data.subjects.filter((s) => !mine.has(s.id));
  const err = assign.error ?? remove.error;
  const busy = assign.isPending || remove.isPending;
  return (
    <Card className="mt-4" aria-label={`Subjects of ${cls.name}`}>
      <div className="flex items-center justify-between mb-3">
        <h3 className="font-display text-lg">{cls.name}: {assigned.length} subject{assigned.length === 1 ? "" : "s"}</h3>
        <Button variant="secondary" onClick={onClose}>Close</Button>
      </div>
      <div className="grid md:grid-cols-2 gap-6">
        <div>
          <h4 className="text-sm font-semibold mb-1">Assigned</h4>
          {assigned.length === 0 && <p className="text-sm text-ink/60">None yet.</p>}
          <ul className="space-y-1">
            {assigned.map((s) => (
              <li key={s.id} className="flex items-center justify-between text-sm"><span>{s.name}</span>
                {!disabled && <button type="button" className="underline text-stamp" disabled={busy} onClick={() => remove.mutate({ academic_year: year, class_levels: [cls.id], subjects: [s.id] })} aria-label={`Remove ${s.name} from ${cls.name}`}>Remove</button>}
              </li>
            ))}
          </ul>
          {!disabled && assigned.length > 0 && <button type="button" className="underline text-xs mt-2" disabled={busy} onClick={() => remove.mutate({ academic_year: year, class_levels: [cls.id], subjects: assigned.map((s) => s.id) })}>Remove all from {cls.name}</button>}
        </div>
        <div>
          <h4 className="text-sm font-semibold mb-1">Available to add</h4>
          {available.length === 0 && <p className="text-sm text-ink/60">Every subject is assigned.</p>}
          <ul className="space-y-1">
            {available.map((s) => (
              <li key={s.id} className="flex items-center justify-between text-sm"><span>{s.name}</span>
                {!disabled && <button type="button" className="underline" disabled={busy} onClick={() => assign.mutate({ academic_year: year, class_levels: [cls.id], subjects: [s.id] })} aria-label={`Add ${s.name} to ${cls.name}`}>Add</button>}
              </li>
            ))}
          </ul>
          {!disabled && available.length > 0 && <button type="button" className="underline text-xs mt-2" disabled={busy} onClick={() => assign.mutate({ academic_year: year, class_levels: [cls.id], all_subjects: true })}>Add all to {cls.name}</button>}
        </div>
      </div>
      {err && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(err)}</p>}
    </Card>
  );
}

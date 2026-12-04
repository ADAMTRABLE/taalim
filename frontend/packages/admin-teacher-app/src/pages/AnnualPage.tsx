import { useEffect, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useAcademicYears, useClassLevels, useSubjects, useTerms } from "../lib/queries/academics";
import { useAnnual, useComputeAnnual, useDecide, usePolicy, useSavePolicy, type AnnualPupil, type Policy } from "../lib/queries/annual";
import { errorMessage } from "../lib/queries/util";

export function AnnualPage() {
  const years = useAcademicYears(); const levels = useClassLevels();
  const [year, setYear] = useState(""); const [level, setLevel] = useState("");
  useEffect(() => { if (!year && years.data?.length) setYear((years.data.find((y) => y.is_current) ?? years.data[0]).id); }, [years.data, year]);
  const overview = useAnnual(year, level);
  const compute = useComputeAnnual();
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Year-end results</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">Combine the terms into a yearly result, see where each pupil stands, and decide who is promoted. Pupils whose promotion is decided keep their year-end results as they were.</p>
      <div className="space-y-6 max-w-5xl">
        <PolicyCard year={year} />
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <SelectField label="Academic year" id="an-year" value={year} onChange={setYear} options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name }))} />
            <SelectField label="Class" id="an-level" value={level} onChange={setLevel} placeholder="Choose a class…" options={(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))} />
            <Button type="button" disabled={!year || !level || compute.isPending} onClick={() => compute.mutate({ year, level })}>{compute.isPending ? "Calculating…" : "Calculate annual results"}</Button>
          </div>
          {compute.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(compute.error)}</p>}
          {compute.isSuccess && <p role="status" className="text-sm text-chalkboard-light mt-2">Annual results calculated.</p>}
        </Card>
        {overview.data && (
          <Card className="p-0 overflow-hidden">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Pos.</th><th>Pupil</th><th>Overall</th><th>Subjects</th><th>Suggestion</th><th className="pr-4">Decision</th></tr></thead>
              <tbody className="divide-y divide-ink/5">
                {overview.data.pupils.map((p) => <PupilRow key={p.pupil} p={p} year={year} total={overview.data!.terms_in_year} />)}
                {overview.data.pupils.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-center text-ink/40">No pupils were enrolled in this class that year.</td></tr>}
              </tbody>
            </table>
          </Card>
        )}
      </div>
    </AppShell>
  );
}

const METHODS = [
  { value: "average", label: "Average of the terms" }, { value: "weighted", label: "Weighted terms" },
  { value: "total", label: "Total of the terms" }, { value: "none", label: "No annual result" },
];

function PolicyCard({ year }: { year: string }) {
  const policy = usePolicy(); const save = useSavePolicy(); const terms = useTerms(); const subjects = useSubjects();
  const [draft, setDraft] = useState<Policy | null>(null);
  useEffect(() => { if (policy.data && !draft) setDraft(policy.data); }, [policy.data, draft]);
  if (!draft) return null;
  const yearTerms = (terms.data ?? []).filter((t) => t.academic_year === year).sort((a, b) => a.sequence - b.sequence);
  const weightTotal = yearTerms.reduce((n, t) => n + Number(draft.term_weights?.[String(t.sequence)] ?? 0), 0);
  const set = (patch: Partial<Policy>) => setDraft({ ...draft, ...patch });
  const toggleSubject = (id: string) => set({ promotion_required_subjects: draft.promotion_required_subjects.includes(id) ? draft.promotion_required_subjects.filter((x) => x !== id) : [...draft.promotion_required_subjects, id] });
  return (
    <Card>
      <h2 className="font-semibold text-ink mb-3">Year-end rules</h2>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <SelectField label="How terms combine" id="po-method" value={draft.annual_method} onChange={(v) => set({ annual_method: v as Policy["annual_method"] })} options={METHODS} />
        <TextField label="Promotion needs an average of" id="po-avg" type="number" min={0} max={100} value={draft.promotion_min_average} onChange={(e) => set({ promotion_min_average: e.target.value })} />
        <TextField label="and at least this in each required subject" id="po-sub" type="number" min={0} max={100} value={draft.promotion_subject_min} onChange={(e) => set({ promotion_subject_min: e.target.value })} />
      </div>
      {draft.annual_method === "weighted" && (
        <fieldset className="mt-3"><legend className="text-sm text-ink/70 mb-1">Weight of each term (must total 100%)</legend>
          <div className="flex flex-wrap gap-3 items-end">
            {yearTerms.map((t) => <TextField key={t.id} label={t.name} id={`po-w-${t.sequence}`} type="number" min={0} max={100} value={String(draft.term_weights?.[String(t.sequence)] ?? "")} onChange={(e) => set({ term_weights: { ...draft.term_weights, [String(t.sequence)]: Number(e.target.value) } })} />)}
            <span className={`text-sm ${weightTotal === 100 ? "text-chalkboard-light" : "text-stamp"}`}>Total {weightTotal}%</span>
          </div>
        </fieldset>
      )}
      <fieldset className="mt-3"><legend className="text-sm text-ink/70 mb-1">Subjects a pupil must pass to be promoted</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {(subjects.data ?? []).map((s) => <label key={s.id} className="text-sm flex items-center gap-1.5"><input type="checkbox" checked={draft.promotion_required_subjects.includes(s.id)} onChange={() => toggleSubject(s.id)} /> {s.name}</label>)}
        </div>
      </fieldset>
      <div className="mt-4 flex items-center gap-3">
        <Button type="button" disabled={save.isPending} onClick={() => save.mutate({ ...draft, promotion_min_average: String(draft.promotion_min_average), promotion_subject_min: String(draft.promotion_subject_min) })}>Save rules</Button>
        {save.isSuccess && <span role="status" className="text-sm text-chalkboard-light">Saved ✓</span>}
        {save.isError && <span role="alert" className="text-sm text-stamp">{errorMessage(save.error)}</span>}
      </div>
    </Card>
  );
}

const SUGGEST = { promote: "Promote", review: "Needs a look", no_results: "No results" } as const;
const DECISION = { promote: "Promoted", repeat: "To repeat", conditional: "Promoted on trial" } as Record<string, string>;

function PupilRow({ p, year, total }: { p: AnnualPupil; year: string; total: number }) {
  const decide = useDecide();
  // Until the user chooses, show the saved decision, else what the rules suggest (the suggestion changes once results are calculated).
  const [picked, setPicked] = useState<"promote" | "repeat" | "conditional" | null>(null);
  const [typedReason, setTypedReason] = useState<string | null>(null);
  const choice = picked ?? (p.decision as "promote" | "repeat" | "conditional" | null) ?? (p.suggestion === "promote" ? "promote" : "repeat");
  const reason = typedReason ?? p.decision_reason;
  const setChoice = setPicked, setReason = setTypedReason;
  const gaps = p.subjects.some((s) => s.terms < total);
  return (
    <tr className="align-top">
      <td className="px-4 py-3 font-data">{p.position ?? "—"}</td>
      <td className="py-3"><div className="font-medium">{p.name}</div><div className="text-xs text-ink/50 font-data">{p.admission_number}</div></td>
      <td className="py-3 font-data font-semibold">{p.overall_average ?? "—"}</td>
      <td className="py-3 text-xs text-ink/70">{p.subjects.map((s) => `${s.subject} ${s.average}${s.grade ? ` (${s.grade})` : ""}`).join(" · ") || "—"}{gaps && <div className="text-stamp">Missing a term for some subjects</div>}</td>
      <td className="py-3"><span className={p.suggestion === "promote" ? "text-chalkboard-light font-semibold" : "text-stamp font-semibold"}>{SUGGEST[p.suggestion]}</span>
        {p.reasons.length > 0 && <ul className="text-xs text-ink/70 list-disc pl-4 mt-1">{p.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}</td>
      <td className="py-3 pr-4">
        {p.suggestion === "no_results" ? <span className="text-ink/40">—</span> : (
          <div className="flex flex-col gap-1 min-w-[11rem]">
            <select aria-label={`Decision for ${p.name}`} value={choice} onChange={(e) => setChoice(e.target.value as never)} className="border border-ink/20 bg-white rounded-sm px-2 py-1 text-sm">
              <option value="promote">Promoted</option><option value="conditional">Promoted on trial</option><option value="repeat">To repeat</option>
            </select>
            {choice !== "promote" && <input aria-label={`Reason for ${p.name}`} placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} className="border border-ink/20 bg-white rounded-sm px-2 py-1 text-sm" />}
            <button type="button" className="text-left text-sm underline" disabled={decide.isPending} onClick={() => decide.mutate({ pupil: p.pupil, year, decision: choice, reason })}>Save decision</button>
            {p.decision && !decide.isPending && !decide.isError && <span className="text-xs text-chalkboard-light">Decided: {DECISION[p.decision]}</span>}
            {decide.isError && <span role="alert" className="text-xs text-stamp">{errorMessage(decide.error)}</span>}
          </div>
        )}
      </td>
    </tr>
  );
}

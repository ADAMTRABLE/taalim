import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useClassLevels } from "../lib/queries/academics";
import { errorMessage } from "../lib/queries/util";
import {
  useAddSetType, useDeleteScheme, useDeleteSetType, useExamSetTypes, usePolicy, useSavePolicy, useSaveScheme, useSchemes, useUpdateSetType,
  type ResultScheme, type SchemeComponent,
} from "../lib/queries/resultSchemes";

const METHODS = [
  { value: "weighted", label: "Weighted: each exam set counts a percentage" },
  { value: "average", label: "Average of the exam sets" },
  { value: "best_n", label: "Average of the best few exam sets" },
];
const BASES = [
  { value: "annual", label: "The year's result (the terms combined)" },
  { value: "last_term", label: "The last term's result" },
  { value: "last_term_set", label: "One exam set in the last term, e.g. End of term" },
  { value: "best_set", label: "Each subject's best exam set in the year" },
];

function describe(s: ResultScheme) {
  const counted = s.components.filter((c) => c.included);
  const parts = counted.map((c) => (s.method === "weighted" ? `${c.set_type_name} ${Number(c.weight_percent)}%` : c.set_type_name)).join(", ");
  const how = s.method === "weighted" ? "Weighted" : s.method === "average" ? "Average of" : `Best ${s.best_n} of`;
  return `${how}: ${parts}`;
}

export function ResultSchemesPage() {
  const sets = useExamSetTypes();
  const schemes = useSchemes();
  const levels = useClassLevels();
  const policy = usePolicy();
  const addSet = useAddSetType();
  const updSet = useUpdateSetType();
  const delSet = useDeleteSetType();
  const save = useSaveScheme();
  const delScheme = useDeleteScheme();
  const savePolicy = useSavePolicy();

  const [newSetName, setNewSetName] = useState("");
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");
  const [from, setFrom] = useState("");
  const [method, setMethod] = useState<"weighted" | "average" | "best_n">("weighted");
  const [bestN, setBestN] = useState("2");
  const [rule, setRule] = useState<"rescale" | "zero">("rescale");
  const [rows, setRows] = useState<Record<string, { included: boolean; weight: string }>>({});
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const activeSets = (sets.data ?? []).filter((s) => s.is_active);
  const row = (id: string) => rows[id] ?? { included: true, weight: "0" };
  const setRow = (id: string, patch: Partial<{ included: boolean; weight: string }>) => setRows({ ...rows, [id]: { ...row(id), ...patch } });
  const total = activeSets.filter((s) => row(s.id).included).reduce((t, s) => t + Number(row(s.id).weight || 0), 0);

  function preset(kind: "end" | "equal") {
    const next: typeof rows = {};
    const last = activeSets[activeSets.length - 1]?.id;
    for (const s of activeSets) {
      if (kind === "end") next[s.id] = { included: s.id === last, weight: s.id === last ? "100" : "0" };
      else next[s.id] = { included: true, weight: (100 / activeSets.length).toFixed(2) };
    }
    setRows(next);
    setMethod(kind === "end" ? "weighted" : "average");
  }

  async function run(fn: () => Promise<unknown>, ok: string) {
    setErr(""); setMsg("");
    try { await fn(); setMsg(ok); } catch (x) { setErr(errorMessage(x)); }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const components: SchemeComponent[] = activeSets.map((s) => ({ set_type: s.id, weight_percent: row(s.id).weight || 0, included: row(s.id).included }));
    await run(async () => {
      await save.mutateAsync({
        name: name.trim() || "Term result scheme", class_level: level || null, effective_from: from || null, method,
        best_n: method === "best_n" ? Number(bestN) : null, missing_rule: rule, is_active: true, components,
      });
      setName("");
    }, "Scheme saved.");
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Term results setup</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">
        Each term has exam sets (for example Beginning of term, Midterm and End of term). Say here how your school turns them into the term result, and what the
        year-end promotion is decided on. Without a scheme, the weights on each assessment are used as before.
      </p>
      {err && <p role="alert" className="text-sm text-stamp mb-3">{err}</p>}
      {msg && <p role="status" className="text-sm text-chalkboard-light mb-3">{msg}</p>}
      <div className="max-w-4xl space-y-6">
        <Card>
          <h2 className="font-display text-xl mb-2">1. What counts toward a term result</h2>
          <p className="text-sm text-ink/60 mb-3">The exam sets the school runs each term, and the term's continuous assessment (the activities and tests teachers give during the term). Step 2 says how much each one counts.</p>
          {!activeSets.length && (
            <div className="mb-3 text-sm">
              <p className="text-ink/60 mb-2">None yet. Start with the usual three, then rename or add as your school needs.</p>
              <Button variant="secondary" onClick={() => run(async () => { for (const [i, n] of ["Beginning of term", "Midterm", "End of term"].entries()) await addSet.mutateAsync({ name: n, sequence: i + 1 }); }, "Exam sets added.")}>Add Beginning, Midterm and End of term</Button>
            </div>
          )}
          <ul className="divide-y divide-ink/10 mb-3">
            {(sets.data ?? []).map((s) => (
              <li key={s.id} className="flex items-center justify-between py-2 text-sm">
                <span>{s.sequence}. <strong>{s.name}</strong>{s.kind === "continuous" && <em className="text-ink/60"> (continuous assessment)</em>}{!s.is_active && <em className="text-ink/50"> (switched off)</em>}</span>
                <span className="flex gap-2">
                  <Button variant="secondary" onClick={() => run(() => updSet.mutateAsync({ id: s.id, is_active: !s.is_active }), "Updated.")}>{s.is_active ? "Switch off" : "Switch on"}</Button>
                  <Button variant="secondary" onClick={() => run(() => delSet.mutateAsync(s.id), "Removed.")}>Delete</Button>
                </span>
              </li>
            ))}
          </ul>
          {!(sets.data ?? []).some((s) => s.kind === "continuous") && (
            <div className="mb-3">
              <Button variant="secondary" onClick={() => run(() => addSet.mutateAsync({ name: "Continuous assessment", sequence: 0, kind: "continuous" }), "Continuous assessment added.")}>Add continuous assessment</Button>
            </div>
          )}
          <form className="flex items-end gap-3" onSubmit={(e) => { e.preventDefault(); void run(async () => { await addSet.mutateAsync({ name: newSetName.trim(), sequence: (sets.data?.length ?? 0) + 1 }); setNewSetName(""); }, "Exam set added."); }} aria-label="New exam set">
            <TextField label="New exam set" id="set-name" value={newSetName} onChange={(e) => setNewSetName(e.target.value)} placeholder="e.g. Mock exam" />
            <Button type="submit" disabled={!newSetName.trim()}>Add</Button>
          </form>
        </Card>

        <Card>
          <h2 className="font-display text-xl mb-2">2. How the term result is built</h2>
          <ul className="mb-4 space-y-2">
            {(schemes.data ?? []).map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 text-sm border-b border-ink/10 pb-2">
                <span><strong>{s.name}</strong> · {s.class_level_name}{s.effective_from ? ` · from ${s.effective_from}` : ""}{!s.is_active ? " · off" : ""}<br /><span className="text-ink/60">{describe(s)}</span></span>
                <Button variant="secondary" onClick={() => run(() => delScheme.mutateAsync(s.id), "Removed.")}>Delete</Button>
              </li>
            ))}
            {schemes.data && !schemes.data.length && <li className="text-sm text-ink/60">No scheme yet, so assessment weights apply as before.</li>}
          </ul>
          <form onSubmit={submit} className="space-y-3" aria-label="New result scheme">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <TextField label="Name" id="sch-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Upper primary" />
              <SelectField label="Applies to" id="sch-level" value={level} onChange={setLevel} placeholder="All classes" options={(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))} />
              <TextField label="Starts from (optional)" id="sch-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <SelectField label="Method" id="sch-method" value={method} onChange={(v) => setMethod(v as typeof method)} options={METHODS} />
              {method === "best_n" && <TextField label="How many sets" id="sch-n" type="number" min={1} value={bestN} onChange={(e) => setBestN(e.target.value)} />}
              <SelectField label="If a set was not held" id="sch-rule" value={rule} onChange={(v) => setRule(v as typeof rule)} options={[{ value: "rescale", label: "Ignore it and rescale the rest" }, { value: "zero", label: "Count it as zero" }]} />
            </div>
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase text-ink/60"><th>Exam set</th><th>Counts?</th>{method === "weighted" && <th>Weight %</th>}</tr></thead>
              <tbody>
                {activeSets.map((s) => (
                  <tr key={s.id} className="border-t border-ink/10">
                    <td className="py-1.5">{s.name}</td>
                    <td><input type="checkbox" aria-label={`${s.name} counts`} checked={row(s.id).included} onChange={(e) => setRow(s.id, { included: e.target.checked })} /></td>
                    {method === "weighted" && <td><input aria-label={`${s.name} weight`} type="number" min={0} max={100} step="0.01" className="w-24 border border-ink/20 rounded-sm px-2 py-1" value={row(s.id).weight} onChange={(e) => setRow(s.id, { weight: e.target.value })} disabled={!row(s.id).included} /></td>}
                  </tr>
                ))}
              </tbody>
            </table>
            {method === "weighted" && <p className={`text-sm ${total === 100 ? "text-chalkboard-light" : "text-stamp"}`}>Weights add up to {total}%{total === 100 ? "" : ", they must make 100%"}.</p>}
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="secondary" onClick={() => preset("end")} disabled={!activeSets.length}>End of term only</Button>
              <Button type="button" variant="secondary" onClick={() => preset("equal")} disabled={!activeSets.length}>Equal average</Button>
              <Button type="submit" disabled={!activeSets.length || save.isPending}>Save scheme</Button>
            </div>
          </form>
        </Card>

        <Card>
          <h2 className="font-display text-xl mb-2">3. What promotion is decided on</h2>
          <p className="text-sm text-ink/60 mb-3">The year's marks are still worked out as set under Year-end results. This only chooses which marks the promotion rules are checked against.</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 items-end">
            <SelectField label="Promotion is based on" id="basis" value={policy.data?.promotion_basis ?? "annual"} onChange={(v) => run(() => savePolicy.mutateAsync({ promotion_basis: v }), "Saved.")} options={BASES} />
            {policy.data?.promotion_basis === "last_term_set" && (
              <SelectField label="Which exam set" id="basis-set" value={policy.data.promotion_set_type ?? ""} placeholder="Choose one" onChange={(v) => run(() => savePolicy.mutateAsync({ promotion_set_type: v || null }), "Saved.")} options={activeSets.map((s) => ({ value: s.id, label: s.name }))} />
            )}
          </div>
        </Card>
      </div>
    </AppShell>
  );
}

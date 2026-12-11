import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { ReportPreview } from "../components/reports/ReportPreview";
import { useTerms } from "../lib/queries/academics";
import { useRoster } from "../lib/queries/roster";
import { useClassOptions } from "../lib/classOptions";
import { useCreateStarterLayouts, useLayoutOptions, useReportLayouts, useReportPreview, useSaveLayout, type ReportLayout, type ReportParams } from "../lib/queries/resultsReports";
import { draftProblem, emptyDraft, fromLayout, layoutPayload, moveBlock, toggleIn, type Draft } from "../lib/reportDesigner";
import { errorMessage } from "../lib/queries/util";

/**
 * Setup > Results report designer. A layout chooses which exam sets and figures a printed report shows, and in what order.
 * It never changes how a result is calculated: that is the result scheme (Term results setup).
 */
export function ReportDesignerPage() {
  const options = useLayoutOptions();
  const layouts = useReportLayouts();
  const save = useSaveLayout();
  const starters = useCreateStarterLayouts();
  const blocks = useMemo(() => (options.data?.blocks ?? []).map((b) => b.key), [options.data]);
  const [editing, setEditing] = useState<string | null>(null);       // layout id, or "new"
  const [draft, setDraft] = useState<Draft | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  const [msg, setMsg] = useState("");

  useEffect(() => { setMsg(""); }, [editing]);

  function open(l: ReportLayout | null) {
    if (l) { setEditing(l.id); setDraft(fromLayout(l, blocks)); setHidden(blocks.filter((b) => !l.column_order.includes(b))); }
    else { setEditing("new"); setDraft(emptyDraft(blocks)); setHidden([]); }
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!draft) return;
    const problem = draftProblem(draft);
    if (problem) { setMsg(problem); return; }
    setMsg("");
    save.mutate({ id: editing && editing !== "new" ? editing : undefined, body: layoutPayload(draft, hidden) }, {
      onSuccess: (l) => { setEditing(l.id); setMsg("Saved."); },
      onError: (err) => setMsg(errorMessage(err)),
    });
  }
  function toggleActive(l: ReportLayout) {
    save.mutate({ id: l.id, body: { is_active: !l.is_active } }, { onError: (err) => setMsg(errorMessage(err)) });
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Results report designer</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">
        Choose what a printed results report shows: which exam sets, which figures, and in what order. Save it as a layout and use it again every term. A layout never changes how a result is calculated; that is the result scheme.
      </p>
      <div className="grid lg:grid-cols-[18rem_1fr] gap-6 max-w-6xl">
        <Card>
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-display text-lg">Layouts</h2>
            <Button onClick={() => open(null)}>New layout</Button>
          </div>
          {layouts.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
          {layouts.data?.length === 0 && (
            <div className="text-sm text-ink/70 mb-3">
              <p className="mb-2">No layouts yet. Start from the four usual ones: Individual Examination Report, Visitation Day Report, Term Report Card and Examination Broadsheet.</p>
              <Button variant="secondary" disabled={starters.isPending} onClick={() => starters.mutate()}>{starters.isPending ? "Creating…" : "Create the starter layouts"}</Button>
            </div>
          )}
          <ul className="divide-y divide-ink/10" aria-label="Layouts">
            {(layouts.data ?? []).map((l) => (
              <li key={l.id} className={`py-2 text-sm ${editing === l.id ? "bg-marigold/10 -mx-2 px-2" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <button type="button" className="text-left font-semibold underline-offset-2 hover:underline" onClick={() => open(l)}>{l.name}</button>
                  <button type="button" className="text-xs underline" onClick={() => toggleActive(l)} aria-label={`${l.is_active ? "Deactivate" : "Activate"} ${l.name}`}>{l.is_active ? "Deactivate" : "Activate"}</button>
                </div>
                <div className="text-xs text-ink/50">{options.data?.kinds.find((k) => k.key === l.kind)?.label ?? l.kind}{l.is_active ? "" : " · inactive"}</div>
              </li>
            ))}
          </ul>
        </Card>

        {draft ? (
          <div className="space-y-4">
            <Card>
              <form onSubmit={submit} aria-label="Layout" className="space-y-5">
                <div className="grid md:grid-cols-2 gap-3">
                  <TextField label="Layout name" id="ld-name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} required maxLength={100} />
                  <SelectField label="Type" id="ld-kind" value={draft.kind} onChange={(v) => setDraft({ ...draft, kind: v })} options={(options.data?.kinds ?? []).map((k) => ({ value: k.key, label: k.label }))} />
                </div>

                <fieldset>
                  <legend className="text-sm font-semibold text-ink mb-1">Exam sets to show</legend>
                  <p className="text-xs text-ink/50 mb-2">Leave all unticked to show every set in the school's result scheme. A layout that shows only some sets prints as interim (provisional).</p>
                  <div className="flex flex-wrap gap-x-5 gap-y-1">
                    {(options.data?.set_types ?? []).map((t) => (
                      <label key={t.id} className="text-sm"><input type="checkbox" checked={draft.set_types.includes(t.id)} onChange={() => setDraft({ ...draft, set_types: toggleIn(draft.set_types, t.id) })} /> {t.name}</label>
                    ))}
                  </div>
                </fieldset>

                <fieldset>
                  <legend className="text-sm font-semibold text-ink mb-1">Information to show</legend>
                  <div className="grid sm:grid-cols-2 md:grid-cols-3 gap-x-5 gap-y-1">
                    {(options.data?.fields ?? []).map((f) => (
                      <label key={f.key} className="text-sm"><input type="checkbox" checked={!!draft.fields[f.key]} onChange={() => setDraft({ ...draft, fields: { ...draft.fields, [f.key]: !draft.fields[f.key] } })} /> {f.label}</label>
                    ))}
                  </div>
                </fieldset>

                <fieldset>
                  <legend className="text-sm font-semibold text-ink mb-1">Column order</legend>
                  <ol className="max-w-sm divide-y divide-ink/10 border border-ink/10 rounded-sm" aria-label="Column order">
                    {draft.order.map((b, i) => (
                      <li key={b} className="flex items-center justify-between px-3 py-1.5 text-sm">
                        <label className={hidden.includes(b) ? "text-ink/40" : ""}><input type="checkbox" checked={!hidden.includes(b)} onChange={() => setHidden(toggleIn(hidden, b))} /> {options.data?.blocks.find((x) => x.key === b)?.label ?? b}</label>
                        <span className="flex gap-2">
                          <button type="button" className="underline text-xs disabled:opacity-30" disabled={i === 0} onClick={() => setDraft({ ...draft, order: moveBlock(draft.order, b, -1) })} aria-label={`Move ${b} earlier`}>Up</button>
                          <button type="button" className="underline text-xs disabled:opacity-30" disabled={i === draft.order.length - 1} onClick={() => setDraft({ ...draft, order: moveBlock(draft.order, b, 1) })} aria-label={`Move ${b} later`}>Down</button>
                        </span>
                      </li>
                    ))}
                  </ol>
                </fieldset>

                <label className="text-sm block"><input type="checkbox" checked={draft.is_active} onChange={() => setDraft({ ...draft, is_active: !draft.is_active })} /> Active (available when printing)</label>
                <div className="flex items-center gap-3">
                  <Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save layout"}</Button>
                  {msg && <span role="status" className={`text-sm ${msg === "Saved." ? "text-chalkboard" : "text-stamp"}`}>{msg}</span>}
                </div>
              </form>
            </Card>
            {editing && editing !== "new" && <LayoutPreview layoutId={editing} />}
          </div>
        ) : (
          <p className="text-sm text-ink/60 self-center">Choose a layout on the left, or make a new one.</p>
        )}
      </div>
    </AppShell>
  );
}

/** See a saved layout on a real pupil before printing. */
function LayoutPreview({ layoutId }: { layoutId: string }) {
  const terms = useTerms();
  const { options } = useClassOptions();
  const [termChoice, setTermChoice] = useState("");
  const [classKey, setClassKey] = useState("");
  const [pupil, setPupil] = useState("");
  const termId = termChoice || (terms.data?.find((t) => t.is_current) ?? terms.data?.[0])?.id || "";
  const cls = options.find((o) => o.value === classKey);
  const roster = useRoster({ stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel });
  const params: ReportParams | null = termId && pupil ? { view: "term", scope: "pupil", term: termId, pupil, layout: layoutId } : null;
  const preview = useReportPreview(params);
  return (
    <Card>
      <h2 className="font-display text-lg mb-1">Preview</h2>
      <p className="text-sm text-ink/60 mb-3">Save first, then see the saved layout on a pupil's results.</p>
      <div className="grid md:grid-cols-3 gap-3 mb-3">
        <SelectField label="Term" id="lp-term" value={termId} onChange={setTermChoice} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
        <SelectField label="Class" id="lp-class" value={classKey} onChange={(v) => { setClassKey(v); setPupil(""); }} placeholder="Choose…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
        <SelectField label="Pupil" id="lp-pupil" value={pupil} onChange={setPupil} placeholder="Choose…" options={(roster.data ?? []).map((p) => ({ value: p.id, label: `${p.first_name} ${p.last_name}` }))} />
      </div>
      {preview.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(preview.error)}</p>}
      {preview.data && <ReportPreview table={preview.data} />}
    </Card>
  );
}

import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useClassLevels, useSubjects } from "../lib/queries/academics";
import { useAddBand, useCreateScale, useDeleteBand, useDeleteScale, useGradingScales, useNewVersion, useUpdateScale, type GradingScale } from "../lib/queries/grading";
import { errorMessage } from "../lib/queries/util";
import { useApplyGradingPreset, useSetupStatus } from "../lib/queries/examFlow";
import { unwrap } from "../lib/queries/util";
import { api } from "../lib/apiClient";

// Starting points a school can adjust. The PLE-style bands should be checked against the school's own practice.
const PRESETS: Record<string, { name: string; bands: [number, number, string, number | null][] }> = {
  letters: { name: "Letter grades (A–E)", bands: [[80, 100, "A", null], [70, 79, "B", null], [60, 69, "C", null], [50, 59, "D", null], [0, 49, "E", null]] },
  ple: { name: "PLE style (D1–F9)", bands: [[90, 100, "D1", 1], [80, 89, "D2", 2], [70, 79, "C3", 3], [60, 69, "C4", 4], [55, 59, "C5", 5], [50, 54, "C6", 6], [45, 49, "P7", 7], [40, 44, "P8", 8], [0, 39, "F9", 9]] },
  competency: { name: "Competency descriptors", bands: [[80, 100, "Exceeding", 4], [60, 79, "Meeting", 3], [40, 59, "Approaching", 2], [0, 39, "Beginning", 1]] },
};

function appliesTo(s: GradingScale) {
  const parts = [s.class_level_name, s.subject_name].filter(Boolean);
  const where = parts.length ? parts.join(" · ") : s.is_default ? "Whole school (default)" : "Not applied anywhere";
  return s.effective_from ? `${where} · from ${s.effective_from}` : where;
}

export function GradingPage() {
  const scales = useGradingScales();
  const [openId, setOpenId] = useState<string | null>(null);
  const create = useCreateScale();
  const [name, setName] = useState("");
  const [preset, setPreset] = useState("letters");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function addScale(e: FormEvent) {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const p = PRESETS[preset];
      const first = !(scales.data?.length);
      const made = (await create.mutateAsync({ name: name.trim() || p.name, is_default: first })) as GradingScale;
      for (const [lo, hi, label, points] of p.bands) {
        await unwrap(api.POST("/api/v1/schools/grading-bands/", { body: { grading_scale: made.id, min_score: lo, max_score: hi, grade_label: label, points } }));
      }
      setName(""); setOpenId(made.id); await scales.refetch();
    } catch (x) { setErr(errorMessage(x)); } finally { setBusy(false); }
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Grading</h1>
      <p className="text-ink/60 text-sm mb-6">Decide how marks become grades. A scale can apply to the whole school, one class, one subject, or both, and can start from a date. The most specific scale wins. Results remember which scale produced them, and a scale used for published results is never edited: make a new version instead.</p>
      <div className="max-w-4xl space-y-4">
        <LevelGrading />
        <Card>
          <form onSubmit={addScale} className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end" aria-label="New grading scale">
            <TextField label="Name" id="g-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Upper primary" />
            <SelectField label="Start from" id="g-preset" value={preset} onChange={setPreset} options={Object.entries(PRESETS).map(([v, p]) => ({ value: v, label: p.name }))} />
            <Button type="submit" disabled={busy}>{busy ? "Creating…" : "Create scale"}</Button>
          </form>
          {err && <p role="alert" className="text-sm text-stamp mt-2">{err}</p>}
        </Card>
        {scales.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {scales.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(scales.error)}</p>}
        {scales.data?.length === 0 && <p className="text-sm text-ink/60">No grading scale yet. Create one above. Until then, results get no grade.</p>}
        {scales.data?.map((s) => <ScaleCard key={s.id} scale={s} open={openId === s.id} onToggle={() => setOpenId(openId === s.id ? null : s.id)} />)}
      </div>
    </AppShell>
  );
}

function ScaleCard({ scale, open, onToggle }: { scale: GradingScale; open: boolean; onToggle: () => void }) {
  const levels = useClassLevels(); const subjects = useSubjects();
  const update = useUpdateScale(); const del = useDeleteScale(); const version = useNewVersion();
  const addBand = useAddBand(); const delBand = useDeleteBand();
  const [band, setBand] = useState({ lo: "", hi: "", label: "", points: "" });
  const [msg, setMsg] = useState("");
  const fail = (e: unknown) => setMsg(errorMessage(e));
  const frozenNote = scale.in_use ? "Used by results" : "";
  const sorted = [...scale.bands].sort((a, b) => b.min_score - a.min_score);

  function submitBand(e: FormEvent) {
    e.preventDefault(); setMsg("");
    addBand.mutate({ grading_scale: scale.id, min_score: Number(band.lo), max_score: Number(band.hi), grade_label: band.label, points: band.points === "" ? null : Number(band.points) }, {
      onSuccess: () => setBand({ lo: "", hi: "", label: "", points: "" }), onError: fail,
    });
  }
  const set = (patch: Record<string, unknown>) => { setMsg(""); update.mutate({ id: scale.id, name: scale.name, ...patch }, { onError: fail }); };

  return (
    <Card>
      <button type="button" className="w-full text-left flex flex-wrap items-baseline justify-between gap-2" onClick={onToggle} aria-expanded={open}>
        <span className="font-semibold text-ink">{scale.name}</span>
        <span className="text-sm text-ink/60">{appliesTo(scale)}{frozenNote && ` · ${frozenNote}`}</span>
      </button>
      {scale.gaps.length > 0 && <p role="status" className="text-sm text-stamp mt-2">Marks {scale.gaps.join(", ")} have no grade yet.</p>}
      {open && (
        <div className="mt-4 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <SelectField label="Class" id={`c-${scale.id}`} value={scale.class_level ?? ""} onChange={(v) => set({ class_level: v || null })} options={[{ value: "", label: "All classes" }, ...(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))]} />
            <SelectField label="Subject" id={`s-${scale.id}`} value={scale.subject ?? ""} onChange={(v) => set({ subject: v || null })} options={[{ value: "", label: "All subjects" }, ...(subjects.data ?? []).map((l) => ({ value: l.id, label: l.name }))]} />
            <TextField label="Applies from (date)" id={`d-${scale.id}`} type="date" value={scale.effective_from ?? ""} onChange={(e) => set({ effective_from: e.target.value || null })} />
          </div>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={scale.is_default} onChange={(e) => set({ is_default: e.target.checked })} /> Use as the whole-school default when no more specific scale applies
          </label>
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase text-ink/60"><th className="py-1">Grade</th><th>From</th><th>To</th><th>Points</th><th /></tr></thead>
            <tbody>
              {sorted.map((b) => (
                <tr key={b.id} className="border-t border-ink/10">
                  <td className="py-1.5 font-medium">{b.grade_label}</td><td>{b.min_score}</td><td>{b.max_score}</td><td>{b.points ?? "—"}</td>
                  <td className="text-right"><button type="button" className="text-stamp underline" onClick={() => { setMsg(""); delBand.mutate(b.id, { onError: fail }); }} aria-label={`Remove band ${b.grade_label}`}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          <form onSubmit={submitBand} className="grid grid-cols-2 md:grid-cols-5 gap-3 items-end" aria-label={`Add a band to ${scale.name}`}>
            <TextField label="Grade" id={`bl-${scale.id}`} value={band.label} onChange={(e) => setBand({ ...band, label: e.target.value })} maxLength={16} required />
            <TextField label="From" id={`bf-${scale.id}`} type="number" min={0} max={100} value={band.lo} onChange={(e) => setBand({ ...band, lo: e.target.value })} required />
            <TextField label="To" id={`bt-${scale.id}`} type="number" min={0} max={100} value={band.hi} onChange={(e) => setBand({ ...band, hi: e.target.value })} required />
            <TextField label="Points" id={`bp-${scale.id}`} type="number" min={0} value={band.points} onChange={(e) => setBand({ ...band, points: e.target.value })} />
            <Button type="submit" disabled={addBand.isPending}>Add band</Button>
          </form>
          <div className="flex flex-wrap items-center gap-4">
            <Button type="button" onClick={() => { setMsg(""); version.mutate(scale.id, { onError: fail }); }} disabled={version.isPending}>Make a new version</Button>
            {!scale.in_use && <button type="button" className="text-sm text-stamp underline" onClick={() => { if (window.confirm(`Delete the scale “${scale.name}”?`)) del.mutate(scale.id, { onError: fail }); }}>Delete scale</button>}
          </div>
          {msg && <p role="alert" className="text-sm text-stamp">{msg}</p>}
        </div>
      )}
    </Card>
  );
}

/** Each class level can have its own grading rules (descriptors in lower primary, letters, PLE-style D1 to F9). */
function LevelGrading() {
  const status = useSetupStatus();
  const apply = useApplyGradingPreset();
  const levels = status.data?.grading.levels ?? [];
  const presets = status.data?.grading.presets ?? [];
  const [preset, setPreset] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [replace, setReplace] = useState(false);
  const [msg, setMsg] = useState("");
  const chosen = preset || presets[0]?.key || "";
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const label = { level: "Own scale", default: "School default", none: "No scale" } as const;

  function run(e: FormEvent) {
    e.preventDefault(); setMsg(""); apply.reset();
    apply.mutate({ preset: chosen, class_levels: picked, replace }, {
      onSuccess: (r) => {
        setPicked([]);
        setMsg(`${r.applied_to.length ? `Applied to ${r.applied_to.join(", ")}.` : "Nothing applied."}${r.kept_existing.length ? ` Kept the existing scale for ${r.kept_existing.join(", ")}.` : ""}`);
      },
    });
  }
  if (!levels.length) return null;
  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-1">Grading for each class level</h2>
      <p className="text-sm text-ink/60 mb-3">Tick the levels to give them their own scale from a starter. You can edit the bands afterwards. A level without its own scale uses the school default.</p>
      <form onSubmit={run} aria-label="Grading by class level">
        <ul className="divide-y divide-ink/10 mb-3">
          {levels.map((l) => (
            <li key={l.class_level} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" checked={picked.includes(l.class_level)} onChange={() => toggle(l.class_level)} /> <strong>{l.name}</strong></label>
              <span className={l.scope === "none" ? "text-stamp" : "text-ink/70"}>{label[l.scope]}{l.scale ? ` · ${l.scale}` : ""}</span>
            </li>
          ))}
        </ul>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <SelectField label="Starter" id="lg-preset" value={chosen} onChange={setPreset} options={presets.map((p) => ({ value: p.key, label: p.label }))} />
          <label className="text-sm flex items-center gap-2"><input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} /> Replace a level's own scale if it has one</label>
          <Button type="submit" disabled={apply.isPending || picked.length === 0 || !chosen}>{apply.isPending ? "Applying…" : "Apply to ticked levels"}</Button>
        </div>
        {msg && <p role="status" className="text-sm mt-3">{msg}</p>}
        {apply.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(apply.error)}</p>}
      </form>
    </Card>
  );
}

import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { errorMessage } from "../../lib/queries/util";
import { useDeletePeriod, usePeriods, useSavePeriod } from "../../lib/queries/termRules";

/** The school's bell schedule: numbered lessons with start/end times, and breaks that cannot hold a lesson. */
export function PeriodsSection() {
  const q = usePeriods();
  const save = useSavePeriod();
  const del = useDeletePeriod();
  const [f, setF] = useState({ number: "1", label: "", start_time: "08:00", end_time: "08:40", is_break: false });
  const rows = [...(q.data ?? [])].filter((p) => !p.class_level).sort((a, b) => a.number - b.number);
  const inp = "border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm";

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate(
      { number: Number(f.number), label: f.label || (f.is_break ? "Break" : `Period ${f.number}`), start_time: f.start_time, end_time: f.end_time, is_break: f.is_break, class_level: null },
      { onSuccess: () => setF({ ...f, number: String(Number(f.number) + 1), label: "", start_time: f.end_time, is_break: false }) },
    );
  }

  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-1">7. Daily periods (bell schedule)</h2>
      <p className="text-ink/50 text-sm mb-4">Lessons are placed on these periods, so two lessons can never overlap and nothing is timetabled in a break.</p>
      <Card>
        <ul className="divide-y divide-ink/10 mb-4" aria-label="Periods">
          {rows.map((p) => (
            <li key={p.id} className="flex items-center justify-between py-2 text-sm">
              <span className="font-data w-8">{p.number}</span>
              <span className="flex-1">{p.label}{p.is_break && <span className="ml-2 text-xs text-ink/50">(break)</span>}</span>
              <span className="font-data text-ink/60 w-32">{p.start_time.slice(0, 5)} – {p.end_time.slice(0, 5)}</span>
              <button type="button" className="text-stamp text-xs underline" onClick={() => del.mutate(p.id)}>Remove</button>
            </li>
          ))}
          {rows.length === 0 && <li className="text-sm text-ink/40 py-2">No periods yet — timetable slots then use free-form times.</li>}
        </ul>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <label className="text-xs">No.<input aria-label="Period number" type="number" min={1} className={`${inp} block w-20`} value={f.number} onChange={(e) => setF({ ...f, number: e.target.value })} required /></label>
          <label className="text-xs">Label<input aria-label="Period label" className={`${inp} block`} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} placeholder="Period 1" /></label>
          <label className="text-xs">Starts<input aria-label="Period start" type="time" className={`${inp} block`} value={f.start_time} onChange={(e) => setF({ ...f, start_time: e.target.value })} required /></label>
          <label className="text-xs">Ends<input aria-label="Period end" type="time" className={`${inp} block`} value={f.end_time} onChange={(e) => setF({ ...f, end_time: e.target.value })} required /></label>
          <label className="text-xs flex items-center gap-1 pb-2"><input type="checkbox" checked={f.is_break} onChange={(e) => setF({ ...f, is_break: e.target.checked })} /> Break</label>
          <Button type="submit" disabled={save.isPending}>{save.isPending ? "Adding…" : "Add period"}</Button>
        </form>
        {(save.error || del.error) && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(save.error ?? del.error)}</p>}
      </Card>
    </section>
  );
}

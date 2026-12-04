import { useMemo, useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { TextArea } from "../../components/ui/Confidential";
import { PupilPicker } from "../../components/PupilPicker";
import { useDiscipline, useRecordIncident } from "../../lib/queries/welfare";
import { errorMessage } from "../../lib/queries/util";

const todayIso = () => new Date().toLocaleDateString("en-CA");

export function DisciplineTab() {
  const list = useDiscipline();
  const record = useRecordIncident();
  const [pupil, setPupil] = useState("");
  const [date, setDate] = useState(todayIso());
  const [description, setDescription] = useState("");
  const [action, setAction] = useState("");
  const [saved, setSaved] = useState(false);
  const [filter, setFilter] = useState("");

  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return (list.data ?? [])
      .filter((r) => !q || `${r.pupil_name} ${r.pupil_admission_number}`.toLowerCase().includes(q))
      .sort((a, b) => b.incident_date.localeCompare(a.incident_date));
  }, [list.data, filter]);

  function submit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    record.mutate(
      { pupil, incident_date: date, description: description.trim(), action_taken: action.trim() },
      { onSuccess: () => { setDescription(""); setAction(""); setPupil(""); setSaved(true); } },
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <Card>
        <h2 className="font-display text-xl font-medium text-ink mb-1">Record an incident</h2>
        <p className="text-sm text-ink/60 mb-4">Only for pupils in your own class, unless you are the head teacher or an administrator. Recorded incidents cannot be edited.</p>
        <form onSubmit={submit} className="space-y-4">
          <PupilPicker id="inc-pupil" value={pupil} onChange={setPupil} />
          <TextField label="Date of incident" id="inc-date" type="date" max={todayIso()} value={date} onChange={(e) => setDate(e.target.value)} required />
          <TextArea label="What happened" id="inc-desc" value={description} onChange={(e) => setDescription(e.target.value)} required maxLength={5000} />
          <TextArea label="Action taken (optional)" id="inc-action" value={action} onChange={(e) => setAction(e.target.value)} maxLength={5000} />
          {record.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(record.error)}</p>}
          {saved && <p role="status" className="text-sm text-chalkboard">Incident recorded.</p>}
          <Button type="submit" disabled={record.isPending || !pupil || !description.trim()}>{record.isPending ? "Saving…" : "Record incident"}</Button>
        </form>
      </Card>
      <div>
        <div className="flex items-end justify-between gap-3 mb-4">
          <h2 className="font-display text-xl font-medium text-ink">Incidents</h2>
          <input aria-label="Filter incidents by pupil" placeholder="Filter by name…" value={filter} onChange={(e) => setFilter(e.target.value)}
            className="border border-ink/20 bg-white rounded-sm px-3 py-1.5 text-sm w-48" />
        </div>
        {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {list.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(list.error)}</p>}
        {list.data && shown.length === 0 && <p className="text-sm text-ink/40">{list.data.length === 0 ? "No incidents recorded for the pupils you can see." : "No match."}</p>}
        <ul className="space-y-3">
          {shown.map((r) => (
            <li key={r.id}>
              <Card className="py-4">
                <div className="flex justify-between gap-3">
                  <h3 className="font-semibold text-ink">{r.pupil_name} <span className="font-normal text-ink/50 text-sm">{r.pupil_admission_number}</span></h3>
                  <span className="text-xs font-semibold uppercase tracking-wide text-ink/50">{r.incident_date}</span>
                </div>
                <p className="text-sm text-ink/80 mt-1 whitespace-pre-wrap">{r.description}</p>
                {r.action_taken && <p className="text-sm text-ink/70 mt-2 whitespace-pre-wrap"><b>Action taken:</b> {r.action_taken}</p>}
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

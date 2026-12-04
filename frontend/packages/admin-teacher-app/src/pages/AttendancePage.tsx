import { useEffect, useMemo, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { useTerms } from "../lib/queries/academics";
import { useClassOptions } from "../lib/classOptions";
import { useRoster } from "../lib/queries/roster";
import { useAttendanceForDate, useBulkMarkAttendance } from "../lib/queries/attendance";
import { useAttendanceQueue } from "../lib/offline/useAttendanceQueue";
import { isNetworkError, type AttendanceStatus } from "../lib/offline/attendanceQueue";
import { errorMessage } from "../lib/queries/util";

const STATUSES: { value: AttendanceStatus; label: string; active: string }[] = [
  { value: "present", label: "Present", active: "bg-chalkboard text-manila border-chalkboard" },
  { value: "absent", label: "Absent", active: "bg-stamp text-manila border-stamp" },
  { value: "late", label: "Late", active: "bg-marigold text-ink border-marigold" },
  { value: "excused", label: "Excused", active: "bg-ink text-manila border-ink" },
];

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time

export function AttendancePage() {
  const terms = useTerms();
  const { options: classOptions } = useClassOptions();
  const [termId, setTermId] = useState("");
  const [classKey, setClassKey] = useState("");
  const [date, setDate] = useState(today());
  const [draft, setDraft] = useState<Record<string, AttendanceStatus>>({});
  const [notice, setNotice] = useState<{ kind: "ok" | "queued" | "error"; text: string } | null>(null);

  useEffect(() => {
    if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id);
  }, [terms.data, termId]);
  useEffect(() => { setDraft({}); setNotice(null); }, [termId, classKey, date]);

  const cls = classOptions.find((o) => o.value === classKey);
  const scope = { term: termId, stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel };
  const roster = useRoster({ stream: scope.stream, classLevel: scope.classLevel });
  const recorded = useAttendanceForDate(date);
  const bulk = useBulkMarkAttendance();
  const { queue, entries, online, syncing, flush, lastOutcome, dismissOutcome } = useAttendanceQueue();

  const serverStatus = useMemo(() => new Map((recorded.data ?? []).map((r) => [r.pupil, r.status as AttendanceStatus])), [recorded.data]);
  const queuedStatus = useMemo(
    () => new Map(entries.filter((e) => e.date === date).map((e) => [e.pupil, e.status])),
    [entries, date],
  );
  // What the teacher sees: their unsaved tap > a queued (offline) mark > what the server has.
  const current = (pupilId: string) => draft[pupilId] ?? queuedStatus.get(pupilId) ?? serverStatus.get(pupilId);

  // Once the queue drains, "waiting to sync" is no longer true.
  useEffect(() => {
    if (entries.length === 0) setNotice((n) => (n?.kind === "queued" ? null : n));
  }, [entries.length]);

  const pupils = roster.data ?? [];
  const dirtyIds = Object.keys(draft);
  const unmarked = pupils.filter((p) => !current(p.id)).length;
  const nameById = new Map(pupils.map((p) => [p.id, `${p.first_name} ${p.last_name}`]));

  function markAllPresent() {
    setDraft(Object.fromEntries(pupils.map((p) => [p.id, "present" as AttendanceStatus])));
  }

  async function save() {
    const payload = dirtyIds.map((pupil) => ({ pupil, status: draft[pupil] }));
    if (payload.length === 0) return;
    const queueThem = () => {
      payload.forEach((e) => queue.enqueue({ ...scope, pupil: e.pupil, date, status: e.status, reasonCode: "" }));
      setDraft({});
      setNotice({ kind: "queued", text: `${payload.length} mark${payload.length === 1 ? "" : "s"} saved on this device — they’ll sync when you’re back online.` });
    };
    if (!navigator.onLine) return queueThem();
    try {
      await bulk.mutateAsync({ date, scope, entries: payload });
      setDraft({});
      setNotice({ kind: "ok", text: `Register saved — ${payload.length} mark${payload.length === 1 ? "" : "s"} recorded.` });
    } catch (err) {
      if (isNetworkError(err)) return queueThem(); // connection dropped mid-save: nothing is lost
      setNotice({ kind: "error", text: errorMessage(err) });
    }
  }

  const ready = Boolean(termId && cls);

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Attendance</h1>
      <p className="text-ink/60 text-sm mb-6">Mark the register for your class. Works offline — marks sync when you reconnect.</p>

      <SyncBanner online={online} pending={entries.length} syncing={syncing} onSync={() => void flush()} />

      {lastOutcome && (lastOutcome.conflicts.length > 0 || lastOutcome.rejected.length > 0) && (
        <Card className="mb-6 border-stamp/40">
          <div className="flex items-start justify-between gap-4">
            <div role="alert" className="text-sm">
              {lastOutcome.conflicts.length > 0 && (
                <>
                  <p className="font-semibold text-stamp mb-1">Some marks were not applied — someone else changed these records after you marked them:</p>
                  <ul className="list-disc pl-5 text-ink/80 mb-2">
                    {lastOutcome.conflicts.map((c) => (
                      <li key={`${c.pupil}-${c.date}`}>
                        {nameById.get(c.pupil) ?? "A pupil"} on {c.date}: you marked <b>{c.attempted_status}</b>, the register now says <b>{c.server_status}</b>. The register’s version was kept.
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {lastOutcome.rejected.map((r, i) => <p key={i} className="text-stamp">{r.message}</p>)}
            </div>
            <Button variant="secondary" onClick={dismissOutcome}>Dismiss</Button>
          </div>
        </Card>
      )}

      <Card className="mb-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <SelectField label="Term" id="att-term" value={termId} onChange={setTermId}
            options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <SelectField label="Class" id="att-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…"
            options={classOptions.map((o) => ({ value: o.value, label: o.label }))} />
          <TextField label="Date" id="att-date" type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} />
        </div>
      </Card>

      {!ready ? (
        <p className="text-sm text-ink/50">Pick a class to mark its register.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <p className="text-sm text-ink/60" aria-live="polite">
              {pupils.length} pupils · {unmarked === 0 ? "everyone marked" : `${unmarked} not yet marked`}
            </p>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={markAllPresent} disabled={pupils.length === 0}>Mark all present</Button>
              <Button onClick={() => void save()} disabled={dirtyIds.length === 0 || bulk.isPending}>
                {bulk.isPending ? "Saving…" : `Save register${dirtyIds.length ? ` (${dirtyIds.length})` : ""}`}
              </Button>
            </div>
          </div>

          {notice && (
            <p role={notice.kind === "error" ? "alert" : "status"}
               className={`text-sm mb-3 ${notice.kind === "error" ? "text-stamp" : notice.kind === "queued" ? "text-marigold-dark" : "text-chalkboard-light"}`}>
              {notice.text}
            </p>
          )}

          <Card className="p-0 overflow-hidden">
            <ul className="divide-y divide-ink/5">
              {pupils.map((p) => {
                const status = current(p.id);
                const isQueued = queuedStatus.has(p.id) && !draft[p.id];
                return (
                  <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 px-6 py-3">
                    <div>
                      <span className="text-sm text-ink">{p.first_name} {p.last_name}</span>
                      <span className="ml-3 font-data text-xs text-ink/40">{p.admission_number}</span>
                      {isQueued && <span className="ml-3 text-xs font-semibold text-marigold-dark">waiting to sync</span>}
                    </div>
                    <div role="radiogroup" aria-label={`Attendance for ${p.first_name} ${p.last_name}`} className="flex gap-1.5">
                      {STATUSES.map((s) => (
                        <button
                          key={s.value} role="radio" aria-checked={status === s.value}
                          onClick={() => setDraft((d) => ({ ...d, [p.id]: s.value }))}
                          className={`px-3 py-1.5 text-xs font-semibold border rounded-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold ${
                            status === s.value ? s.active : "border-ink/20 text-ink/70 hover:border-ink/40"
                          }`}
                        >
                          {s.label}
                        </button>
                      ))}
                    </div>
                  </li>
                );
              })}
              {pupils.length === 0 && <li className="px-6 py-6 text-center text-sm text-ink/40">No active pupils enrolled in this class.</li>}
            </ul>
          </Card>
        </>
      )}
    </AppShell>
  );
}

function SyncBanner({ online, pending, syncing, onSync }: { online: boolean; pending: number; syncing: boolean; onSync: () => void }) {
  if (online && pending === 0) return null;
  return (
    <div
      role="status"
      className={`mb-6 flex items-center justify-between gap-4 px-4 py-3 rounded-sm border text-sm ${
        online ? "border-marigold/50 bg-marigold/10 text-ink" : "border-stamp/40 bg-stamp/10 text-ink"
      }`}
    >
      <span>
        {!online && <b className="text-stamp">You’re offline. </b>}
        {pending > 0
          ? `${pending} mark${pending === 1 ? " is" : "s are"} saved on this device and waiting to sync.`
          : "You can keep marking — changes will be saved on this device."}
      </span>
      {online && pending > 0 && <Button variant="secondary" onClick={onSync} disabled={syncing}>{syncing ? "Syncing…" : "Sync now"}</Button>}
    </div>
  );
}

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { useSubjects, useTerms } from "../lib/queries/academics";
import { useStaffList } from "../lib/queries/staff";
import { useClassOptions } from "../lib/classOptions";
import { useCreateSlot, useDeleteSlot, useTeacherAssignments, useTermTimetable } from "../lib/queries/timetable";
import { errorMessage } from "../lib/queries/util";

const DAYS = [
  { n: 1, label: "Mon" }, { n: 2, label: "Tue" }, { n: 3, label: "Wed" }, { n: 4, label: "Thu" }, { n: 5, label: "Fri" },
] as const;
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

/** Default 40-minute periods from 08:00 — editable per slot. */
function defaultTimes(period: number): { start: string; end: string } {
  const startMin = 8 * 60 + (period - 1) * 40;
  const fmt = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  return { start: fmt(startMin), end: fmt(startMin + 40) };
}

export function TimetablePage() {
  const terms = useTerms();
  const subjects = useSubjects();
  const staff = useStaffList();
  const { options: classOptions } = useClassOptions();
  // A timetable belongs to a stream, or to the whole class when the class has no streams.
  const streamOptions = classOptions;

  const [termId, setTermId] = useState("");
  const [streamKey, setStreamKey] = useState("");
  const [editing, setEditing] = useState<{ day: number; period: number } | null>(null);

  useEffect(() => {
    if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id);
  }, [terms.data, termId]);
  useEffect(() => setEditing(null), [termId, streamKey]);

  const picked = streamOptions.find((o) => o.value === streamKey);
  const streamId = picked?.stream;
  const classLevelId = picked?.classLevel;
  const termSlots = useTermTimetable(termId);
  const assignments = useTeacherAssignments(termId);
  const slots = (termSlots.data ?? []).filter((s: any) => (streamId ? s.stream === streamId : !s.stream && s.class_level === classLevelId));
  const subjectName = new Map((subjects.data ?? []).map((s) => [s.id, s.name]));
  const staffName = new Map((staff.data ?? []).map((s) => [s.id, `${s.first_name} ${s.last_name}`]));
  const del = useDeleteSlot();

  const slotAt = (day: number, period: number) => slots.find((s) => s.day_of_week === day && s.period_number === period);

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Timetable</h1>
      <p className="text-ink/60 text-sm mb-8">Build a class’s weekly timetable. A teacher can’t be booked in two places at once.</p>

      <Card className="mb-6">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SelectField label="Term" id="tt-term" value={termId} onChange={setTermId}
            options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <SelectField label="Class" id="tt-stream" value={streamKey} onChange={setStreamKey} placeholder="Choose a class…"
            options={streamOptions.map((o) => ({ value: o.value, label: o.label }))} />
        </div>
      </Card>

      {!picked ? (
        <p className="text-sm text-ink/50">Pick a class to build its timetable.</p>
      ) : (
        <>
          <Card className="p-0 overflow-x-auto mb-6">
            <table className="w-full text-sm border-collapse min-w-[720px]">
              <thead>
                <tr className="text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
                  <th className="px-3 py-3 text-left font-semibold w-20">Period</th>
                  {DAYS.map((d) => <th key={d.n} className="px-3 py-3 text-left font-semibold">{d.label}</th>)}
                </tr>
              </thead>
              <tbody>
                {PERIODS.map((p) => (
                  <tr key={p} className="border-b border-ink/5 align-top">
                    <th className="px-3 py-2 text-left font-data text-xs text-ink/50 font-normal">
                      P{p}<br />{defaultTimes(p).start}
                    </th>
                    {DAYS.map((d) => {
                      const slot = slotAt(d.n, p);
                      const isEditing = editing?.day === d.n && editing.period === p;
                      return (
                        <td key={d.n} className="px-1.5 py-1.5 w-1/5">
                          {slot ? (
                            <div className="bg-chalkboard/10 border-l-2 border-chalkboard rounded-sm px-2 py-1.5 group">
                              <div className="font-semibold text-ink">{subjectName.get(slot.subject) ?? "Subject"}</div>
                              <div className="text-xs text-ink/60">{staffName.get(slot.staff) ?? "Teacher"}</div>
                              {slot.room && <div className="text-xs font-data text-ink/40">{slot.room}</div>}
                              <button
                                onClick={() => del.mutate(slot.id)}
                                aria-label={`Remove ${subjectName.get(slot.subject) ?? "slot"} on ${d.label} period ${p}`}
                                className="text-xs text-stamp underline opacity-60 hover:opacity-100 mt-1"
                              >
                                Remove
                              </button>
                            </div>
                          ) : (
                            <button
                              onClick={() => setEditing({ day: d.n, period: p })}
                              aria-label={`Add class on ${d.label} period ${p}`}
                              className={`w-full h-14 border border-dashed rounded-sm text-ink/30 hover:text-ink/70 hover:border-ink/40 transition-colors ${
                                isEditing ? "border-marigold text-marigold" : "border-ink/15"
                              }`}
                            >
                              +
                            </button>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          {editing && (
            <SlotForm
              key={`${editing.day}-${editing.period}`}
              day={editing.day} period={editing.period} termId={termId} streamId={streamId} classLevelId={classLevelId}
              subjects={subjects.data ?? []} staffName={staffName}
              assignments={(assignments.data ?? []).filter((a: any) => (streamId ? a.stream === streamId || (!a.stream && a.class_level === classLevelId) : !a.stream && a.class_level === classLevelId))}
              allSlots={termSlots.data ?? []}
              onDone={() => setEditing(null)}
            />
          )}
        </>
      )}
    </AppShell>
  );
}

function SlotForm(props: {
  day: number; period: number; termId: string; streamId?: string; classLevelId?: string;
  subjects: { id: string; name: string }[]; staffName: Map<string, string>;
  assignments: { staff: string; subject: string }[];
  allSlots: { staff: string; day_of_week: number; period_number: number }[];
  onDone: () => void;
}) {
  const create = useCreateSlot();
  const times = defaultTimes(props.period);
  const [subject, setSubject] = useState("");
  const [teacher, setTeacher] = useState("");
  const [room, setRoom] = useState("");
  const [start, setStart] = useState(times.start);
  const [end, setEnd] = useState(times.end);

  // Only subjects with an assigned teacher in this class are bookable.
  const subjectOptions = props.subjects.filter((s) => props.assignments.some((a) => a.subject === s.id));
  const busy = useMemo(
    () => new Set(props.allSlots.filter((s) => s.day_of_week === props.day && s.period_number === props.period).map((s) => s.staff)),
    [props.allSlots, props.day, props.period],
  );
  const teacherOptions = props.assignments
    .filter((a) => a.subject === subject)
    .map((a) => ({
      value: a.staff,
      label: `${props.staffName.get(a.staff) ?? "Teacher"}${busy.has(a.staff) ? " (busy this period)" : ""}`,
    }));
  const dayLabel = DAYS.find((d) => d.n === props.day)?.label;

  // Auto-pick the only teacher assigned to the chosen subject.
  useEffect(() => {
    setTeacher(teacherOptions.length === 1 && !busy.has(teacherOptions[0].value) ? teacherOptions[0].value : "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subject]);

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate(
      {
        ...(props.streamId ? { stream: props.streamId } : { class_level: props.classLevelId }), subject, staff: teacher, term: props.termId,
        day_of_week: props.day as never, period_number: props.period,
        start_time: start, end_time: end, room: room || undefined,
      },
      { onSuccess: props.onDone },
    );
  }

  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-4">{dayLabel} · Period {props.period}</h2>
      <form onSubmit={submit} className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <SelectField label="Subject" id="slot-subject" value={subject} onChange={setSubject} placeholder="Choose…" required
          options={subjectOptions.map((s) => ({ value: s.id, label: s.name }))} />
        <SelectField label="Teacher" id="slot-teacher" value={teacher} onChange={setTeacher} placeholder="Choose…" required
          options={teacherOptions} />
        <TextField label="Room (optional)" id="slot-room" value={room} onChange={(e) => setRoom(e.target.value)} />
        <TextField label="Starts" id="slot-start" type="time" value={start} onChange={(e) => setStart(e.target.value)} required />
        <TextField label="Ends" id="slot-end" type="time" value={end} onChange={(e) => setEnd(e.target.value)} required />
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={create.isPending}>{create.isPending ? "Adding…" : "Add to timetable"}</Button>
          <Button type="button" variant="secondary" onClick={props.onDone}>Cancel</Button>
          {create.error && <span role="alert" className="text-sm text-stamp">{errorMessage(create.error)}</span>}
        </div>
        {subjectOptions.length === 0 && (
          <p className="col-span-full text-xs text-ink/50">
            No teachers are assigned to this class for the term yet — assign them first (Staff → teacher assignments).
          </p>
        )}
      </form>
    </Card>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { useAcademicYears, useClassLevels } from "../lib/queries/academics";
import { useClassOptions } from "../lib/classOptions";
import {
  downloadLetter, lookalikes, nextAdmissionNumber, useAdmitApplication, useApplications, useCreateApplication, useMoveApplication,
  type Application,
} from "../lib/queries/admissions";
import { errorMessage } from "../lib/queries/util";

const STATUSES = ["submitted", "waitlisted", "offered", "accepted", "rejected", "withdrawn"];

export function AdmissionsPage() {
  const [status, setStatus] = useState("");
  const apps = useApplications(status);
  const move = useMoveApplication();
  const [reasonFor, setReasonFor] = useState<{ id: string; to: "rejected" | "withdrawn" } | null>(null);
  const [reason, setReason] = useState("");
  const [admitting, setAdmitting] = useState<Application | null>(null);
  const [letterError, setLetterError] = useState("");
  async function printLetter(id: string, reference: string) {
    setLetterError("");
    try { await downloadLetter(id, `offer-${reference}.pdf`); } catch (e) { setLetterError(errorMessage(e)); }
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Admissions</h1>
      <p className="text-ink/60 text-sm mb-6">From first enquiry to an enrolled pupil: record the application, offer a place, send the letter, admit.</p>
      <NewApplication />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <SelectField label="Status" id="adm-status" value={status} onChange={setStatus} placeholder="Any status" options={STATUSES.map((s) => ({ value: s, label: s }))} />
      </div>
      {(move.error || letterError) && <p role="alert" className="text-sm text-stamp mb-3">{letterError || errorMessage(move.error)}</p>}
      {admitting && <AdmitPanel app={admitting} onDone={() => setAdmitting(null)} />}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-4 py-3">Reference</th><th className="px-4 py-3">Child</th><th className="px-4 py-3">Class sought</th>
              <th className="px-4 py-3">Guardian</th><th className="px-4 py-3">Status</th><th />
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {apps.data?.map((a) => {
              const open = ["submitted", "reviewed", "waitlisted", "offered"].includes(a.status);
              return (
                <tr key={a.id}>
                  <td className="px-4 py-3 font-data text-ink/70">{a.reference}</td>
                  <td className="px-4 py-3">{a.prospective_pupil_name}</td>
                  <td className="px-4 py-3">{a.class_name || "—"} {a.year_name && <span className="text-ink/50">· {a.year_name}</span>}</td>
                  <td className="px-4 py-3">{a.guardian_name || "—"}<div className="font-data text-xs text-ink/50">{a.guardian_contact}</div></td>
                  <td className="px-4 py-3 capitalize">{a.status_label}{a.waiting_position ? ` · #${a.waiting_position}` : ""}</td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    {reasonFor?.id === a.id ? (
                      <form className="flex items-center justify-end gap-2" onSubmit={(e) => { e.preventDefault(); move.mutate({ id: a.id, to: reasonFor.to, reason }, { onSuccess: () => setReasonFor(null) }); }}>
                        <input aria-label="Reason" required value={reason} onChange={(e) => setReason(e.target.value)} className="border border-ink/20 rounded-sm px-2 py-1 text-xs" placeholder="Reason" />
                        <button className="text-xs text-stamp underline" type="submit">Confirm</button>
                        <button className="text-xs underline" type="button" onClick={() => setReasonFor(null)}>Cancel</button>
                      </form>
                    ) : open ? (
                      <>
                        {a.status !== "offered" && <button className="text-xs text-chalkboard underline mr-3" onClick={() => move.mutate({ id: a.id, to: "offered" }, { onSuccess: () => printLetter(a.id, a.reference) })}>Offer place and print letter</button>}
                        {a.status === "submitted" && <button className="text-xs underline mr-3" onClick={() => move.mutate({ id: a.id, to: "waitlisted" })}>Waitlist</button>}
                        {a.status === "offered" && (
                          <button className="text-xs underline mr-3" onClick={() => printLetter(a.id, a.reference)}>Print offer letter</button>
                        )}
                        <button className="text-xs text-chalkboard underline mr-3" onClick={() => setAdmitting(a)}>Admit</button>
                        <button className="text-xs text-stamp underline mr-3" onClick={() => { setReasonFor({ id: a.id, to: "rejected" }); setReason(""); }}>Reject</button>
                        <button className="text-xs text-stamp underline" onClick={() => { setReasonFor({ id: a.id, to: "withdrawn" }); setReason(""); }}>Withdraw</button>
                      </>
                    ) : null}
                  </td>
                </tr>
              );
            })}
            {apps.data?.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-ink/50">No applications yet.</td></tr>}
          </tbody>
        </table>
      </Card>
    </AppShell>
  );
}

function NewApplication() {
  const create = useCreateApplication();
  const levels = useClassLevels();
  const years = useAcademicYears();
  const [f, setF] = useState({ first_name: "", last_name: "", date_of_birth: "", sex: "", guardian_name: "", guardian_contact: "", guardian_relationship: "", previous_school: "", desired_class_level: "", desired_academic_year: "" });
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const dupes = lookalikes(create.error);

  function send(confirm: boolean) {
    const body: Record<string, unknown> = { ...f, confirm_duplicate: confirm };
    for (const k of ["date_of_birth", "sex", "desired_class_level", "desired_academic_year"]) if (!body[k]) delete body[k];
    create.mutate(body, { onSuccess: () => setF((p) => ({ ...p, first_name: "", last_name: "", date_of_birth: "", guardian_name: "", guardian_contact: "", guardian_relationship: "", previous_school: "" })) });
  }

  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg mb-4">New application</h2>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); send(false); }} className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end">
        <TextField label="First name" id="ap-first" value={f.first_name} onChange={(e) => set("first_name")(e.target.value)} required />
        <TextField label="Last name" id="ap-last" value={f.last_name} onChange={(e) => set("last_name")(e.target.value)} required />
        <TextField label="Date of birth" id="ap-dob" type="date" value={f.date_of_birth} onChange={(e) => set("date_of_birth")(e.target.value)} />
        <SelectField label="Sex" id="ap-sex" value={f.sex} onChange={set("sex")} placeholder="—" options={[{ value: "F", label: "Female" }, { value: "M", label: "Male" }]} />
        <TextField label="Guardian name" id="ap-gname" value={f.guardian_name} onChange={(e) => set("guardian_name")(e.target.value)} />
        <TextField label="Guardian phone" id="ap-gphone" value={f.guardian_contact} onChange={(e) => set("guardian_contact")(e.target.value)} />
        <TextField label="Relationship" id="ap-grel" value={f.guardian_relationship} onChange={(e) => set("guardian_relationship")(e.target.value)} placeholder="Mother" />
        <TextField label="Previous school" id="ap-prev" value={f.previous_school} onChange={(e) => set("previous_school")(e.target.value)} />
        <SelectField label="Class sought" id="ap-class" value={f.desired_class_level} onChange={set("desired_class_level")} placeholder="—" options={(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))} />
        <SelectField label="Academic year" id="ap-year" value={f.desired_academic_year} onChange={set("desired_academic_year")} placeholder="—" options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name }))} />
        <div className="col-span-2"><Button type="submit" disabled={create.isPending}>{create.isPending ? "Saving…" : "Save application"}</Button></div>
      </form>
      {create.error && (
        <div role="alert" className="mt-3 text-sm text-stamp">
          {errorMessage(create.error)}
          {dupes.length > 0 && <div className="mt-2"><Button variant="secondary" type="button" onClick={() => send(true)}>Different child — save anyway</Button></div>}
        </div>
      )}
    </Card>
  );
}

function AdmitPanel({ app, onDone }: { app: Application; onDone: () => void }) {
  const admit = useAdmitApplication();
  const years = useAcademicYears();
  const { options } = useClassOptions();
  const [year, setYear] = useState(app.desired_academic_year ?? "");
  const [number, setNumber] = useState("");
  const [cls, setCls] = useState("");
  const dupes = lookalikes(admit.error);

  useEffect(() => { if (year) nextAdmissionNumber(year).then(setNumber).catch(() => undefined); }, [year]);
  useEffect(() => {
    if (!cls && app.desired_class_level) {
      const m = options.find((o) => o.classLevel === app.desired_class_level);
      if (m) setCls(m.value);
    }
  }, [options, app.desired_class_level, cls]);

  function send(confirm: boolean) {
    const o = options.find((x) => x.value === cls);
    admit.mutate({ id: app.id, body: { admission_number: number, academic_year: year, class_level: o?.stream ? null : o?.classLevel ?? null, stream: o?.stream ?? null, confirm_duplicate: confirm } }, { onSuccess: onDone });
  }

  return (
    <Card className="mb-6 border-marigold/60">
      <h2 className="font-display text-lg mb-4">Admit {app.prospective_pupil_name}</h2>
      <form onSubmit={(e) => { e.preventDefault(); send(false); }} className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end">
        <SelectField label="Academic year" id="ad-year" value={year} onChange={setYear} required placeholder="Choose…" options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name }))} />
        <SelectField label="Class" id="ad-class" value={cls} onChange={setCls} required placeholder="Choose…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
        <TextField label="Admission number" id="ad-number" value={number} onChange={(e) => setNumber(e.target.value)} required />
        <div className="flex gap-2"><Button type="submit" disabled={admit.isPending}>{admit.isPending ? "Admitting…" : "Admit pupil"}</Button><Button type="button" variant="secondary" onClick={onDone}>Cancel</Button></div>
      </form>
      {admit.error && (
        <div role="alert" className="mt-3 text-sm text-stamp">
          {errorMessage(admit.error)}
          {dupes.length > 0 && <div className="mt-2"><Button variant="secondary" type="button" onClick={() => send(true)}>Different child — admit anyway</Button></div>}
        </div>
      )}
    </Card>
  );
}

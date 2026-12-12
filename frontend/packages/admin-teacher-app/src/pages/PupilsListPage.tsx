import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { usePupils, useAdmitPupil } from "../lib/queries/pupils";
import { lookalikes } from "../lib/queries/admissions";
import { useAcademicYears, useClassLevels, useStreams } from "../lib/queries/academics";

export function PupilsListPage() {
  const { data: pupils, isLoading } = usePupils();
  const [showForm, setShowForm] = useState(false);

  return (
    <AppShell>
      <div className="flex items-center justify-between mb-1">
        <h1 className="font-display text-3xl font-medium text-ink">Pupils</h1>
        <Button onClick={() => setShowForm((s) => !s)}>{showForm ? "Cancel" : "Admit pupil"}</Button>
      </div>
      <p className="text-ink/60 text-sm mb-8">
        Admission creates the pupil and their first class placement together — a pupil can't exist without one.
      </p>

      {showForm && (
        <div className="mb-8">
          <AdmitPupilForm onDone={() => setShowForm(false)} />
        </div>
      )}

      <Card className="p-0 overflow-hidden">
        {isLoading ? (
          <p className="text-sm text-ink/50 p-6">Loading…</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
                <th className="px-6 py-3 font-semibold">Name</th>
                <th className="px-6 py-3 font-semibold">Admission No.</th>
                <th className="px-6 py-3 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink/5">
              {pupils?.map((p) => (
                <tr key={p.id}>
                  <td className="px-6 py-3">
                    <Link to={`/pupils/${p.id}`} className="text-ink hover:text-marigold underline underline-offset-2">
                      {p.first_name} {p.last_name}
                    </Link>
                  </td>
                  <td className="px-6 py-3 font-data">{p.admission_number}</td>
                  <td className="px-6 py-3">
                    <span className="text-xs uppercase tracking-wide text-chalkboard-light font-semibold">
                      {p.status}
                    </span>
                  </td>
                </tr>
              ))}
              {pupils?.length === 0 && (
                <tr>
                  <td colSpan={3} className="px-6 py-6 text-center text-ink/40">
                    No pupils admitted yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </Card>
    </AppShell>
  );
}

function AdmitPupilForm({ onDone }: { onDone: () => void }) {
  const { data: years } = useAcademicYears();
  const { data: classLevels } = useClassLevels();
  const { data: streams } = useStreams();
  const admitPupil = useAdmitPupil();

  const [admissionNumber, setAdmissionNumber] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [sex, setSex] = useState("");
  const [academicYear, setAcademicYear] = useState("");
  const [classLevel, setClassLevel] = useState("");
  const [stream, setStream] = useState("");

  const dupes = lookalikes(admitPupil.error);

  function handleSubmit(e: FormEvent, confirmDuplicate = false) {
    e.preventDefault();
    admitPupil.mutate(
      {
        admission_number: admissionNumber,
        first_name: firstName,
        last_name: lastName,
        date_of_birth: dateOfBirth || undefined,
        sex: sex || undefined,
        academic_year: academicYear,
        class_level: classLevel || undefined,
        stream: stream || undefined,
        confirm_duplicate: confirmDuplicate || undefined,
      },
      { onSuccess: onDone },
    );
  }

  // Streams belong to a class in one academic year, so the choices follow both.
  const streamsForClass = (streams ?? []).filter((s) => s.class_level === classLevel && (!academicYear || (s as { academic_year?: string }).academic_year === academicYear));

  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-4">Admit a new pupil</h2>
      <form onSubmit={handleSubmit} className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <TextField label="Admission number" id="admit-number" value={admissionNumber} onChange={(e) => setAdmissionNumber(e.target.value)} placeholder="A-001" required />
        <TextField label="First name" id="admit-first" value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
        <TextField label="Last name" id="admit-last" value={lastName} onChange={(e) => setLastName(e.target.value)} required />
        <TextField label="Date of birth (optional)" id="admit-dob" type="date" value={dateOfBirth} onChange={(e) => setDateOfBirth(e.target.value)} />
        <SelectField
          label="Sex (optional)"
          id="admit-sex"
          value={sex}
          onChange={setSex}
          placeholder="—"
          options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }]}
        />
        <SelectField
          label="Academic year"
          id="admit-year"
          value={academicYear}
          onChange={(v) => { setAcademicYear(v); setStream(""); }}
          placeholder="Choose…"
          required
          options={(years ?? []).map((y) => ({ value: y.id, label: y.name }))}
        />
        <SelectField
          label="Class level"
          id="admit-class"
          value={classLevel}
          onChange={(v) => { setClassLevel(v); setStream(""); }}
          placeholder="Choose…"
          options={(classLevels ?? []).map((c) => ({ value: c.id, label: c.name }))}
        />
        {streamsForClass.length > 0 && (
          <SelectField
            label="Stream"
            id="admit-stream"
            value={stream}
            onChange={setStream}
            placeholder="Choose a stream…"
            required
            options={streamsForClass.map((s) => ({ value: s.id, label: s.label }))}
          />
        )}
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={admitPupil.isPending}>
            {admitPupil.isPending ? "Admitting…" : "Admit pupil"}
          </Button>
          {admitPupil.error && (
            <span role="alert" className="text-sm text-stamp">
              {typeof admitPupil.error === "object" && admitPupil.error && "detail" in admitPupil.error
                ? String((admitPupil.error as { detail: unknown }).detail)
                : "Could not admit this pupil — check the details."}
            </span>
          )}
          {dupes.length > 0 && (
            <Button variant="secondary" type="button" onClick={(e) => handleSubmit(e as unknown as FormEvent, true)}>
              Different child — admit anyway
            </Button>
          )}
        </div>
      </form>
    </Card>
  );
}

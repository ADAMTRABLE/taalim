import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useStaffList, useCreateStaff, useUpdateStaff } from "../lib/queries/staff";
import { errorMessage } from "../lib/queries/util";

const ROLE_OPTIONS = [
  { value: "school_admin", label: "School Administrator" },
  { value: "head_teacher", label: "Head Teacher" },
  { value: "deputy_head_teacher", label: "Deputy Head Teacher" },
  { value: "teacher", label: "Teacher" },
  { value: "class_teacher", label: "Class Teacher" },
  { value: "bursar", label: "Bursar / Finance Officer" },
  { value: "registrar", label: "Registrar" },
  { value: "librarian", label: "Librarian" },
  { value: "store_officer", label: "Store / Inventory Officer" },
  { value: "other_staff", label: "Other" },
] as const;

export function StaffPage() {
  const { data: staff, isLoading } = useStaffList();
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const editing = staff?.find((x) => x.id === editingId);

  return (
    <AppShell>
      <div className="flex items-center justify-between mb-1">
        <h1 className="font-display text-3xl font-medium text-ink">Staff</h1>
        <Button onClick={() => setShowForm((s) => !s)}>{showForm ? "Cancel" : "Add staff member"}</Button>
      </div>
      <p className="text-ink/60 text-sm mb-8">Provision accounts for teachers, bursars, and other staff.</p>

      {showForm && (
        <div className="mb-8">
          <AddStaffForm onDone={() => setShowForm(false)} />
        </div>
      )}

      {editing && <div className="mb-8"><ProfileEditor key={editing.id} s={editing as unknown as Record<string, unknown>} onDone={() => setEditingId(null)} /></div>}

      <Card className="p-0 overflow-hidden">
        {isLoading ? (
          <p className="text-sm text-ink/50 p-6">Loading…</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
                <th className="px-6 py-3 font-semibold">Name</th>
                <th className="px-6 py-3 font-semibold">Staff No.</th>
                <th className="px-6 py-3 font-semibold">Role</th>
                <th className="px-6 py-3 font-semibold">Job Title</th>
                <th className="px-6 py-3 font-semibold">Status</th>
                <th className="px-6 py-3 font-semibold"><span className="sr-only">Profile</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink/5">
              {staff?.map((s) => (
                <tr key={s.id}>
                  <td className="px-6 py-3">{s.first_name} {s.last_name}</td>
                  <td className="px-6 py-3 font-data">{s.staff_number}</td>
                  <td className="px-6 py-3 capitalize">{s.role.replace(/_/g, " ")}</td>
                  <td className="px-6 py-3 text-ink/60">{s.job_title || "—"}</td>
                  <td className="px-6 py-3">
                    <span className="text-xs uppercase tracking-wide text-chalkboard-light font-semibold">
                      {s.employment_status}
                    </span>
                  </td>
                  <td className="px-6 py-3 text-right">
                    <button className="underline underline-offset-2 text-chalkboard" aria-label={`Edit profile of ${s.first_name} ${s.last_name}`} onClick={() => { setEditingId(s.id); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Profile</button>
                  </td>
                </tr>
              ))}
              {staff?.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-6 py-6 text-center text-ink/40">
                    No staff added yet.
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

function AddStaffForm({ onDone }: { onDone: () => void }) {
  const createStaff = useCreateStaff();

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [staffNumber, setStaffNumber] = useState("");
  const [role, setRole] = useState("");
  const [usernameOrPhone, setUsernameOrPhone] = useState("");
  const [password, setPassword] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [bio, setBio] = useState<Bio>({});

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createStaff.mutate(
      {
        first_name: firstName,
        last_name: lastName,
        staff_number: staffNumber,
        role: role as never,
        username_or_phone: usernameOrPhone,
        password,
        job_title: jobTitle || undefined,
        ...Object.fromEntries(Object.entries(bio).filter(([, x]) => x !== "")),
      } as never,
      { onSuccess: onDone },
    );
  }

  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-4">New staff member</h2>
      <form onSubmit={handleSubmit} className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <TextField label="First name" id="staff-first" value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
        <TextField label="Last name" id="staff-last" value={lastName} onChange={(e) => setLastName(e.target.value)} required />
        <TextField label="Staff number" id="staff-number" value={staffNumber} onChange={(e) => setStaffNumber(e.target.value)} placeholder="T-003" required />
        <SelectField label="Role" id="staff-role" value={role} onChange={setRole} placeholder="Choose…" required options={ROLE_OPTIONS as unknown as { value: string; label: string }[]} />
        <TextField label="Job title (optional)" id="staff-title" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} placeholder="Senior Teacher" />
        <TextField label="Username or phone" id="staff-username" value={usernameOrPhone} onChange={(e) => setUsernameOrPhone(e.target.value)} required />
        <TextField label="Temporary password" id="staff-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
        <details className="col-span-2 md:col-span-3">
          <summary className="cursor-pointer text-sm text-chalkboard underline underline-offset-2">Bio data (optional — can also be added later)</summary>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mt-4">
            <BioFields v={bio} set={(k, val) => setBio((p) => ({ ...p, [k]: val }))} idp="nf" />
          </div>
        </details>
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={createStaff.isPending}>
            {createStaff.isPending ? "Adding…" : "Add staff member"}
          </Button>
          {createStaff.error && (
            <span role="alert" className="text-sm text-stamp">
              {errorMessage(createStaff.error, "Could not add this staff member — check the details.")}
            </span>
          )}
        </div>
      </form>
    </Card>
  );
}

const QUALIFICATIONS = [
  { value: "certificate", label: "Certificate (Grade III)" }, { value: "diploma", label: "Diploma" },
  { value: "degree", label: "Bachelor's degree" }, { value: "postgraduate", label: "Postgraduate" }, { value: "other", label: "Other" },
];
type Bio = Record<string, string>;
const BIO_KEYS = ["gender", "date_of_birth", "address", "qualification", "qualification_details", "specialisation", "teacher_registration_number",
  "national_id", "emergency_contact_name", "emergency_contact_phone", "emergency_contact_relationship", "phone", "email"] as const;

function BioFields({ v, set, idp, showSensitive = true }: { v: Bio; set: (k: string, val: string) => void; idp: string; showSensitive?: boolean }) {
  const t = (k: string, label: string, extra: Record<string, string> = {}) => (
    <TextField label={label} id={`${idp}-${k}`} value={v[k] ?? ""} onChange={(e) => set(k, e.target.value)} {...extra} />
  );
  return (
    <>
      {t("phone", "Phone")}{t("email", "Email", { type: "email" })}
      <SelectField label="Gender" id={`${idp}-gender`} value={v.gender ?? ""} onChange={(x) => set("gender", x)} placeholder="—" options={[{ value: "F", label: "Female" }, { value: "M", label: "Male" }]} />
      {t("date_of_birth", "Date of birth", { type: "date" })}
      {t("address", "Home address")}
      <SelectField label="Highest qualification" id={`${idp}-qualification`} value={v.qualification ?? ""} onChange={(x) => set("qualification", x)} placeholder="—" options={QUALIFICATIONS} />
      {t("qualification_details", "Institution / course / year")}
      {t("specialisation", "Subjects / specialisation", { placeholder: "Mathematics, Science" })}
      {t("teacher_registration_number", "Teacher registration no.")}
      {showSensitive && <>
        {t("national_id", "National ID (NIN)")}
        {t("emergency_contact_name", "Emergency contact")}
        {t("emergency_contact_phone", "Emergency phone")}
        {t("emergency_contact_relationship", "Relationship")}
      </>}
    </>
  );
}

function ProfileEditor({ s, onDone }: { s: Record<string, unknown>; onDone: () => void }) {
  const update = useUpdateStaff();
  const [v, setV] = useState<Bio>(() => Object.fromEntries(BIO_KEYS.map((k) => [k, String(s[k] ?? "")])));
  const [status, setStatus] = useState(String(s.employment_status));
  const [jobTitle, setJobTitle] = useState(String(s.job_title ?? ""));
  const canSeeSensitive = "national_id" in s;
  function save(e: FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = { ...v, employment_status: status, job_title: jobTitle };
    for (const k of ["date_of_birth"]) if (!body[k]) body[k] = null;
    if (!canSeeSensitive) for (const k of ["national_id", "emergency_contact_name", "emergency_contact_phone", "emergency_contact_relationship"]) delete body[k];
    update.mutate({ id: String(s.id), body }, { onSuccess: onDone });
  }
  return (
    <Card>
      <h2 className="font-display text-lg font-medium text-ink mb-1">{String(s.first_name)} {String(s.last_name)} — profile</h2>
      <p className="text-xs text-ink/50 mb-4">Every change is recorded in the audit log. National ID and emergency contacts are shown only to administrators, the head teacher, the deputy and the staff member.</p>
      <form onSubmit={save} className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <SelectField label="Employment status" id="pe-status" value={status} onChange={setStatus} options={[{ value: "active", label: "Active" }, { value: "on_leave", label: "On leave" }, { value: "terminated", label: "Left the school" }]} />
        <TextField label="Job title" id="pe-title" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} />
        <BioFields v={v} set={(k, val) => setV((p) => ({ ...p, [k]: val }))} idp="pe" showSensitive={canSeeSensitive} />
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save profile"}</Button>
          <Button type="button" variant="secondary" onClick={onDone}>Cancel</Button>
          {update.isError && <span role="alert" className="text-sm text-stamp">{errorMessage(update.error)}</span>}
        </div>
      </form>
    </Card>
  );
}

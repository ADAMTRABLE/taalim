import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { TextArea } from "../../components/ui/Confidential";
import { PupilPicker } from "../../components/PupilPicker";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { useStaffList } from "../../lib/queries/staff";
import { useGrantMedicalAccess, useMedicalRecords, useRevokeMedicalAccess, useSaveMedical, type MedicalRecord } from "../../lib/queries/welfare";
import { errorMessage } from "../../lib/queries/util";

/** Create when `record` is null (pupil chosen in the form), otherwise edit that pupil's record. */
function MedicalForm({ record, onDone }: { record: MedicalRecord | null; onDone: (pupilId: string) => void }) {
  const save = useSaveMedical();
  const [pupil, setPupil] = useState(record?.pupil ?? "");
  const [conditions, setConditions] = useState(record?.condition_notes ?? "");
  const [allergies, setAllergies] = useState(record?.allergies ?? "");
  const [contactName, setContactName] = useState(record?.emergency_contact_name ?? "");
  const [contactPhone, setContactPhone] = useState(record?.emergency_contact_phone ?? "");
  useEffect(() => {
    setPupil(record?.pupil ?? ""); setConditions(record?.condition_notes ?? ""); setAllergies(record?.allergies ?? "");
    setContactName(record?.emergency_contact_name ?? ""); setContactPhone(record?.emergency_contact_phone ?? "");
  }, [record]);

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate(
      { pupil, condition_notes: conditions.trim(), allergies: allergies.trim(), emergency_contact_name: contactName.trim(), emergency_contact_phone: contactPhone.trim() },
      { onSuccess: (r) => onDone((r as MedicalRecord).pupil) },
    );
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      {record ? <p className="text-sm font-semibold text-ink">{record.pupil_name}</p> : <PupilPicker id="med-pupil" value={pupil} onChange={setPupil} />}
      <TextArea label="Medical conditions" id="med-cond" value={conditions} onChange={(e) => setConditions(e.target.value)} maxLength={5000} />
      <TextField label="Allergies" id="med-allergy" value={allergies} onChange={(e) => setAllergies(e.target.value)} maxLength={2000} />
      <div className="grid grid-cols-2 gap-3">
        <TextField label="Emergency contact" id="med-contact" value={contactName} onChange={(e) => setContactName(e.target.value)} maxLength={200} />
        <TextField label="Contact phone" id="med-phone" type="tel" value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} maxLength={32} />
      </div>
      {save.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(save.error)}</p>}
      <Button type="submit" disabled={save.isPending || !pupil}>{save.isPending ? "Saving…" : record ? "Save changes" : "Create record"}</Button>
    </form>
  );
}

function AccessPanel({ record }: { record: MedicalRecord }) {
  const staff = useStaffList();
  const grant = useGrantMedicalAccess();
  const revoke = useRevokeMedicalAccess();
  const [who, setWho] = useState("");
  const taken = new Set(record.access_grants.map((g) => g.staff));
  const choices = (staff.data ?? []).filter((s) => !taken.has(s.id));
  return (
    <div className="mt-6 pt-5 border-t border-ink/10">
      <h3 className="font-semibold text-ink">Also visible to</h3>
      <p className="text-xs text-ink/60 mb-3">Besides administrators, the head teacher and this pupil’s class teacher. People added here can read this record but not change it.</p>
      {record.access_grants.length === 0 && <p className="text-sm text-ink/40 mb-3">Nobody else.</p>}
      <ul className="mb-3 space-y-1">
        {record.access_grants.map((g) => (
          <li key={g.staff} className="flex items-center justify-between text-sm">
            <span>{g.staff_name}</span>
            <button className="text-xs text-stamp underline underline-offset-2" disabled={revoke.isPending}
              onClick={() => { if (window.confirm(`Stop ${g.staff_name} from seeing ${record.pupil_name}’s medical record?`)) revoke.mutate({ record: record.id, staff: g.staff }); }}>
              Remove
            </button>
          </li>
        ))}
      </ul>
      {staff.isError ? (
        <p className="text-xs text-ink/50">Your role cannot list staff, so you cannot add people here.</p>
      ) : (
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <SelectField label="Add a staff member" id="med-grant" value={who} onChange={setWho} placeholder="Choose…"
              options={choices.map((s) => ({ value: s.id, label: `${s.first_name} ${s.last_name}` }))} />
          </div>
          <Button disabled={!who || grant.isPending} onClick={() => grant.mutate({ record: record.id, staff: who }, { onSuccess: () => setWho("") })}>Add</Button>
        </div>
      )}
      {(grant.isError || revoke.isError) && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(grant.error ?? revoke.error)}</p>}
    </div>
  );
}

export function MedicalTab() {
  const list = useMedicalRecords();
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const [selectedPupil, setSelectedPupil] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState("");

  const rows = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return (list.data ?? [])
      .filter((r) => !q || `${r.pupil_name} ${r.pupil_admission_number}`.toLowerCase().includes(q))
      .sort((a, b) => a.pupil_name.localeCompare(b.pupil_name));
  }, [list.data, filter]);
  const selected = (list.data ?? []).find((r) => r.pupil === selectedPupil) ?? null;
  const canEditAccess = role === "school_admin" || role === "head_teacher";

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <div>
        <div className="flex items-end justify-between gap-3 mb-4">
          <h2 className="font-display text-xl font-medium text-ink">Records</h2>
          <Button variant="secondary" onClick={() => { setAdding(true); setSelectedPupil(null); }}>New record</Button>
        </div>
        <input aria-label="Filter medical records by pupil" placeholder="Filter by name…" value={filter} onChange={(e) => setFilter(e.target.value)}
          className="border border-ink/20 bg-white rounded-sm px-3 py-1.5 text-sm w-full mb-3" />
        {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {list.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(list.error)}</p>}
        {list.data && rows.length === 0 && <p className="text-sm text-ink/40">{list.data.length === 0 ? "No medical records for the pupils you can see." : "No match."}</p>}
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.id}>
              <button onClick={() => { setSelectedPupil(r.pupil); setAdding(false); }} aria-current={selectedPupil === r.pupil}
                className={`w-full text-left rounded-sm border px-4 py-3 transition-colors ${selectedPupil === r.pupil ? "border-marigold bg-marigold/10" : "border-ink/10 bg-white/70 hover:border-ink/30"}`}>
                <span className="block font-semibold text-ink text-sm">{r.pupil_name} <span className="font-normal text-ink/50">{r.pupil_admission_number}</span></span>
                {r.allergies && <span className="block text-xs text-stamp mt-0.5">Allergies: {r.allergies}</span>}
              </button>
            </li>
          ))}
        </ul>
      </div>
      <Card>
        {adding && (
          <>
            <h2 className="font-display text-xl font-medium text-ink mb-4">New medical record</h2>
            <MedicalForm record={null} onDone={(id) => { setAdding(false); setSelectedPupil(id); }} />
          </>
        )}
        {!adding && !selected && <p className="text-sm text-ink/50">Choose a pupil to see their record, or create a new one.</p>}
        {!adding && selected && (
          <>
            <h2 className="font-display text-xl font-medium text-ink mb-4">{selected.pupil_name}</h2>
            {selected.can_manage ? (
              <MedicalForm record={selected} onDone={() => undefined} />
            ) : (
              <dl className="space-y-3 text-sm">
                <p className="text-xs text-ink/60">You can read this record but not change it.</p>
                <div><dt className="text-xs font-semibold uppercase tracking-wide text-ink/60">Medical conditions</dt><dd className="whitespace-pre-wrap">{selected.condition_notes || "—"}</dd></div>
                <div><dt className="text-xs font-semibold uppercase tracking-wide text-ink/60">Allergies</dt><dd>{selected.allergies || "—"}</dd></div>
                <div><dt className="text-xs font-semibold uppercase tracking-wide text-ink/60">Emergency contact</dt>
                  <dd>{selected.emergency_contact_name || "—"}{selected.emergency_contact_phone && <> · <a className="underline" href={`tel:${selected.emergency_contact_phone}`}>{selected.emergency_contact_phone}</a></>}</dd></div>
              </dl>
            )}
            {selected.can_manage && canEditAccess && <AccessPanel record={selected} />}
          </>
        )}
      </Card>
    </div>
  );
}

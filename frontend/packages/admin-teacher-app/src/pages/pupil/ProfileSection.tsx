import { useEffect, useRef, useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { errorMessage } from "../../lib/queries/util";
import { downloadBioData, usePupilPhoto, usePupilProfile, useRemovePhoto, useUpdateProfile, useUploadPhoto, type PupilProfile } from "../../lib/queries/pupilProfile";

type Form = Record<string, string>;
const FIELDS = [
  "first_name", "last_name", "other_names", "date_of_birth", "sex", "nationality", "religion", "place_of_birth", "home_address", "village", "district",
  "residence", "house", "previous_school", "previous_class", "learning_support_note", "emergency_name", "emergency_phone", "emergency_relationship",
  "emergency2_name", "emergency2_phone", "emergency2_relationship",
];
const toForm = (p: PupilProfile): Form => Object.fromEntries(FIELDS.map((k) => [k, String((p as unknown as Record<string, unknown>)[k] ?? "")]));

export function ProfileSection({ pupilId, canEdit }: { pupilId: string; canEdit: boolean }) {
  const profile = usePupilProfile(pupilId);
  const update = useUpdateProfile(pupilId);
  const [form, setForm] = useState<Form | null>(null);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => { if (profile.data && !editing) setForm(toForm(profile.data)); }, [profile.data, editing]);
  if (profile.isLoading || !profile.data || !form) return <p className="text-sm text-ink/50">Loading profile…</p>;
  const p = profile.data;
  const set = (k: string) => (v: string) => { setSaved(false); setForm((f) => ({ ...f!, [k]: v })); };
  const f = (k: string) => ({ id: `pf-${k}`, value: form[k] ?? "", onChange: (e: { target: { value: string } }) => set(k)(e.target.value), disabled: !editing });

  function save(e: FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = { ...form };
    if (!body.date_of_birth) body.date_of_birth = null;
    update.mutate(body as never, { onSuccess: () => { setEditing(false); setSaved(true); } });
  }

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display text-xl font-medium text-ink">Bio data</h2>
        <div className="flex gap-2 items-center">
          {saved && <span role="status" className="text-xs text-chalkboard">Saved</span>}
          <BioButton pupilId={pupilId} admission={p.admission_number ?? ""} />
          {canEdit && !editing && <Button variant="secondary" onClick={() => setEditing(true)}>Edit</Button>}
        </div>
      </div>
      {(p.missing?.length ?? 0) > 0 && (
        <p className="text-xs text-ink/60 mb-3" data-testid="missing">Still to collect: {p.missing!.join(", ")}.</p>
      )}
      <Card>
        <Photo pupilId={pupilId} hasPhoto={!!p.has_photo} canEdit={canEdit} />
        <form onSubmit={save} className="grid grid-cols-2 gap-3">
          <TextField label="First name" {...f("first_name")} required />
          <TextField label="Last name" {...f("last_name")} required />
          <TextField label="Other names" {...f("other_names")} />
          <TextField label="Date of birth" type="date" {...f("date_of_birth")} />
          <SelectField label="Sex" id="pf-sex" value={form.sex} onChange={set("sex")} placeholder="—" options={[{ value: "female", label: "Female" }, { value: "male", label: "Male" }]} />
          <SelectField label="Residence" id="pf-residence" value={form.residence} onChange={set("residence")} options={[{ value: "day", label: "Day scholar" }, { value: "boarding", label: "Boarder" }]} />
          <TextField label="House" {...f("house")} />
          <TextField label="Nationality" {...f("nationality")} />
          <TextField label="Religion" {...f("religion")} />
          <TextField label="Place of birth" {...f("place_of_birth")} />
          <TextField label="Home address" {...f("home_address")} />
          <TextField label="Village" {...f("village")} />
          <TextField label="District" {...f("district")} />
          <TextField label="Previous school" {...f("previous_school")} />
          <TextField label="Previous class" {...f("previous_class")} />
          <div className="col-span-2"><TextField label="Learning support needs (shared with teachers)" {...f("learning_support_note")} /></div>
          <p className="col-span-2 text-xs font-semibold uppercase tracking-wide text-ink/60 mt-2">Emergency contacts</p>
          <TextField label="Contact 1 name" {...f("emergency_name")} />
          <TextField label="Contact 1 phone" {...f("emergency_phone")} />
          <TextField label="Contact 1 relationship" {...f("emergency_relationship")} />
          <div />
          <TextField label="Contact 2 name" {...f("emergency2_name")} />
          <TextField label="Contact 2 phone" {...f("emergency2_phone")} />
          <TextField label="Contact 2 relationship" {...f("emergency2_relationship")} />
          {editing && (
            <div className="col-span-2 flex gap-2">
              <Button type="submit" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save bio data"}</Button>
              <Button type="button" variant="secondary" onClick={() => { setEditing(false); setForm(toForm(p)); }}>Cancel</Button>
            </div>
          )}
        </form>
        {update.error && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(update.error)}</p>}
      </Card>
    </section>
  );
}

function Photo({ pupilId, hasPhoto, canEdit }: { pupilId: string; hasPhoto: boolean; canEdit: boolean }) {
  const photo = usePupilPhoto(pupilId, hasPhoto);
  const upload = useUploadPhoto(pupilId);
  const remove = useRemovePhoto(pupilId);
  const input = useRef<HTMLInputElement>(null);
  const err = upload.error ?? remove.error;
  return (
    <div className="flex items-center gap-4 mb-4">
      {photo.data ? (
        <img src={photo.data} alt="Pupil photo" className="w-24 h-28 object-cover rounded-sm border border-ink/10" />
      ) : (
        <div className="w-24 h-28 rounded-sm bg-manila-dark text-ink/40 text-xs flex items-center justify-center text-center">No photo</div>
      )}
      {canEdit && (
        <div className="text-sm">
          <input ref={input} type="file" accept="image/png,image/jpeg" aria-label="Choose photo" className="hidden"
            onChange={(e) => { const file = e.target.files?.[0]; if (file) upload.mutate(file); e.target.value = ""; }} />
          <Button variant="secondary" type="button" disabled={upload.isPending} onClick={() => input.current?.click()}>{upload.isPending ? "Uploading…" : hasPhoto ? "Replace photo" : "Upload photo"}</Button>
          {hasPhoto && <button type="button" className="ml-3 text-xs text-stamp underline" onClick={() => remove.mutate()}>Remove</button>}
          <p className="text-xs text-ink/50 mt-1">PNG or JPEG, up to 2 MB.</p>
          {err && <p role="alert" className="text-xs text-stamp mt-1">{errorMessage(err)}</p>}
        </div>
      )}
    </div>
  );
}

function BioButton({ pupilId, admission }: { pupilId: string; admission: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <>
      <button type="button" className="text-sm text-chalkboard underline" disabled={busy} onClick={async () => {
        setBusy(true); setErr("");
        try { await downloadBioData(pupilId, `bio-data-${admission.replace(/\//g, "-")}.pdf`); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
      }}>{busy ? "Preparing…" : "Bio-data sheet (PDF)"}</button>
      {err && <span role="alert" className="text-xs text-stamp">{err}</span>}
    </>
  );
}

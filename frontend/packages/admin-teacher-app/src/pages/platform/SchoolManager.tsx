import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import {
  useSchoolDetails, useSetSchoolStatus, useUpdateSchool,
  type PlatformSchoolRow, type School, type SchoolDetails, type SchoolStatus,
} from "../../lib/queries/platform";
import { errorMessage } from "../../lib/queries/util";

const statusActions: Record<SchoolStatus, { to: SchoolStatus; label: string; danger?: boolean; warning: string }[]> = {
  active: [
    { to: "suspended", label: "Suspend", danger: true, warning: "Everyone at this school is signed out on their next click, and no one can sign in until you reactivate it. Nothing is deleted." },
    { to: "archived", label: "Archive", danger: true, warning: "The school is closed and cannot be opened. Nothing is deleted, and you can reactivate it later." },
  ],
  suspended: [
    { to: "active", label: "Reactivate", warning: "The school's staff and parents can sign in again." },
    { to: "archived", label: "Archive", danger: true, warning: "The school is closed and cannot be opened. Nothing is deleted, and you can reactivate it later." },
  ],
  archived: [{ to: "active", label: "Reactivate", warning: "The school's staff and parents can sign in again." }],
};

function DetailsForm({ school, tierOptions }: { school: School; tierOptions: string[] }) {
  const update = useUpdateSchool(school.id);
  const [form, setForm] = useState<SchoolDetails>({
    name: school.name,
    motto: school.motto ?? "",
    registration_number: school.registration_number ?? "",
    address: school.address ?? "",
    phone: school.phone ?? "",
    email: school.email ?? "",
    subscription_tier: school.subscription_tier ?? "standard",
  });
  const set = (key: keyof SchoolDetails) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const tiers = Array.from(new Set(["standard", "premium", ...tierOptions]));

  function submit(e: FormEvent) {
    e.preventDefault();
    update.mutate(form);
  }

  return (
    <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
      <TextField id={`m-name-${school.id}`} label="School name" required value={form.name} onChange={set("name")} />
      <div>
        <TextField id={`m-tier-${school.id}`} label="Subscription" list={`tiers-${school.id}`} value={form.subscription_tier} onChange={set("subscription_tier")} />
        <datalist id={`tiers-${school.id}`}>{tiers.map((t) => <option key={t} value={t} />)}</datalist>
      </div>
      <TextField id={`m-motto-${school.id}`} label="Motto" value={form.motto} onChange={set("motto")} />
      <TextField id={`m-reg-${school.id}`} label="Registration number" value={form.registration_number} onChange={set("registration_number")} />
      <TextField id={`m-email-${school.id}`} label="Email" type="email" value={form.email} onChange={set("email")} />
      <TextField id={`m-phone-${school.id}`} label="Phone" value={form.phone} onChange={set("phone")} />
      <div className="md:col-span-2"><TextField id={`m-addr-${school.id}`} label="Address" value={form.address} onChange={set("address")} /></div>
      <div className="md:col-span-2 flex items-center gap-4">
        <Button type="submit" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save changes"}</Button>
        {update.isSuccess && <span role="status" className="text-sm text-chalkboard">Saved.</span>}
        {update.isError && <span role="alert" className="text-sm text-stamp">{errorMessage(update.error)}</span>}
      </div>
    </form>
  );
}

export function SchoolManager({ row, tierOptions, onClose }: { row: PlatformSchoolRow; tierOptions: string[]; onClose: () => void }) {
  const details = useSchoolDetails(row.id);
  const setStatus = useSetSchoolStatus(row.id);
  const [pending, setPending] = useState<SchoolStatus | null>(null);
  const actions = statusActions[row.status];
  const confirming = actions.find((a) => a.to === pending);

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_20rem]">
      <section aria-label={`Details of ${row.name}`}>
        <h3 className="font-display text-lg font-medium text-ink mb-4">{row.name}</h3>
        {details.isLoading && <p className="text-sm text-ink/50" role="status">Loading…</p>}
        {details.isError && <p role="alert" className="text-stamp text-sm">{errorMessage(details.error)}</p>}
        {details.data && <DetailsForm school={details.data} tierOptions={tierOptions} />}
      </section>

      <section aria-label={`Account status of ${row.name}`} className="lg:border-l lg:border-ink/15 lg:pl-8">
        <h3 className="font-display text-lg font-medium text-ink mb-2">Account status</h3>
        <p className="text-sm text-ink/60 mb-4">The school is {row.status}.</p>
        <div className="flex flex-wrap gap-2">
          {actions.map((a) => (
            <Button key={a.to} variant={a.danger ? "danger" : "secondary"} onClick={() => setPending(a.to)} disabled={setStatus.isPending}>
              {a.label}
            </Button>
          ))}
        </div>

        {confirming && (
          <div role="alertdialog" aria-label={`${confirming.label} ${row.name}`} className="mt-4 border border-ink/20 bg-white rounded-sm p-4">
            <p className="text-sm text-ink mb-3">{confirming.warning}</p>
            <div className="flex gap-2">
              <Button
                variant={confirming.danger ? "danger" : "primary"}
                disabled={setStatus.isPending}
                onClick={() => setStatus.mutate(confirming.to, { onSuccess: () => setPending(null) })}
              >
                {setStatus.isPending ? "Working…" : `${confirming.label} ${row.name}`}
              </Button>
              <Button variant="secondary" onClick={() => setPending(null)}>Cancel</Button>
            </div>
          </div>
        )}
        {setStatus.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(setStatus.error)}</p>}

        <div className="mt-8"><Button variant="secondary" onClick={onClose}>Close</Button></div>
      </section>
    </div>
  );
}

import { useEffect, useState } from "react";
import { errorMessage } from "../../lib/queries/util";
import { useSaveSettings, useSchoolSettings, type SchoolSettings } from "../../lib/queries/admin";

export function SettingsTab() {
  const q = useSchoolSettings();
  const save = useSaveSettings();
  const [f, setF] = useState<SchoolSettings | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { if (q.data) setF(q.data); }, [q.data]);
  if (!f) return <p className="text-ink/60">Loading…</p>;
  const set = <K extends keyof SchoolSettings>(k: K, v: SchoolSettings[K]) => setF({ ...f, [k]: v });
  const inp = "block mt-1 border border-ink/20 px-2 py-1 w-full max-w-md bg-white";
  const submit = async () => {
    setErr(""); setMsg("");
    try { await save.mutateAsync(f); setMsg("Settings saved."); } catch (e) { setErr(errorMessage(e)); }
  };
  return (
    <div className="space-y-4 max-w-xl">
      <p className="text-sm text-ink/60">The school's details and a few rules. Logo, colours and the look of receipts and report cards are under Branding; optional modules are under Modules.</p>
      {err && <p role="alert" className="text-stamp text-sm">{err}</p>}
      {msg && <p role="status" className="text-chalkboard text-sm">{msg}</p>}
      <label className="block text-sm">School name<input className={inp} value={f.name} onChange={(e) => set("name", e.target.value)} /></label>
      <label className="block text-sm">Motto<input className={inp} value={f.motto} onChange={(e) => set("motto", e.target.value)} /></label>
      <label className="block text-sm">Registration number<input className={inp} value={f.registration_number} onChange={(e) => set("registration_number", e.target.value)} /></label>
      <label className="block text-sm">Address<textarea className={inp} rows={2} value={f.address} onChange={(e) => set("address", e.target.value)} /></label>
      <label className="block text-sm">Phone<input className={inp} value={f.phone} onChange={(e) => set("phone", e.target.value)} /></label>
      <label className="block text-sm">Email<input className={inp} value={f.email} onChange={(e) => set("email", e.target.value)} /></label>
      <label className="block text-sm">Terms per year<input type="number" min={1} max={4} className={inp} value={f.term_count_per_year} onChange={(e) => set("term_count_per_year", Number(e.target.value))} /></label>
      <label className="block text-sm">Default way to contact parents
        <select className={inp} value={f.default_communication_channel} onChange={(e) => set("default_communication_channel", e.target.value)}><option value="sms">SMS</option><option value="email">Email</option></select>
      </label>
      <label className="block text-sm">Keep records for (years) before they are flagged for review<input type="number" min={1} max={50} className={inp} value={f.data_retention_years} onChange={(e) => set("data_retention_years", Number(e.target.value))} /></label>
      <button className="px-4 py-2 bg-chalkboard text-white text-sm" disabled={save.isPending} onClick={submit}>Save settings</button>
    </div>
  );
}

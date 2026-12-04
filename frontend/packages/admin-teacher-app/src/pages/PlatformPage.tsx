import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { errorMessage } from "../lib/queries/util";
import { openSchool } from "../lib/supportSession";
import {
  useCreateSchool, useDeletePlatformRole, usePermissionCatalog, useSavePlatformRole, useSaveOverrides, useSchoolOverrides, useSchools, useSetSwitch, useSwitches,
  type PermissionCatalog, type PlatformRole,
} from "../lib/queries/platform";

type Tab = "schools" | "builtin" | "custom" | "approvals";

/** Module x action grid. A dot marks what the built-in role has by default. */
function PermissionGrid({ cat, selected, defaults, onToggle }: { cat: PermissionCatalog; selected: Set<string>; defaults?: Set<string>; onToggle: (flag: string) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="text-sm">
        <thead><tr className="text-left text-xs uppercase text-ink/60"><th className="pr-4">Module</th>{cat.actions.map((a) => <th key={a.key} className="px-2">{a.label}</th>)}</tr></thead>
        <tbody>
          {cat.modules.map((m) => (
            <tr key={m.key} className="border-t border-ink/10">
              <td className="pr-4 py-1">{m.label}</td>
              {cat.actions.map((a) => {
                const flag = `${m.key}.${a.key}`;
                if (!cat.flags.includes(flag)) return <td key={a.key} />;
                return (
                  <td key={a.key} className="px-2 text-center">
                    <input type="checkbox" aria-label={`${m.label} ${a.label}`} checked={selected.has(flag)} onChange={() => onToggle(flag)} />
                    {defaults?.has(flag) && <span title="Default for this role" className="text-marigold">·</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function toggled(set: Set<string>, flag: string) {
  const next = new Set(set);
  if (next.has(flag)) next.delete(flag); else next.add(flag);
  return next;
}

function BuiltinTab({ cat }: { cat: PermissionCatalog }) {
  const schools = useSchools();
  const save = useSaveOverrides();
  const [role, setRole] = useState(cat.builtin_roles[0]?.role ?? "");
  const [school, setSchool] = useState("");
  const [note, setNote] = useState("");
  const [wanted, setWanted] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState("");
  const info = cat.builtin_roles.find((r) => r.role === role);
  const schoolOv = useSchoolOverrides(role, school);
  const defaults = useMemo(() => new Set(info?.defaults ?? []), [info]);

  // What this role can do in the chosen scope, starting from the defaults plus the saved overrides for that scope.
  useEffect(() => {
    if (!info) return;
    const ov = school ? schoolOv.data : { grants: info.grants, revokes: info.revokes };
    if (!ov) return;
    const start = new Set(info.defaults);
    ov.grants.forEach((f) => start.add(f));
    ov.revokes.forEach((f) => start.delete(f));
    setWanted(start);
  }, [info, school, schoolOv.data]);

  async function submit() {
    setMsg("");
    const grants = [...wanted].filter((f) => !defaults.has(f));
    const revokes = [...defaults].filter((f) => !wanted.has(f));
    try { await save.mutateAsync({ role, school, grants, revokes, note }); setMsg("Saved. It applies straight away."); } catch (x) { setMsg(errorMessage(x)); }
  }

  return (
    <Card>
      <p className="text-sm text-ink/60 mb-3">Widen or narrow what a built-in role may do. Dots mark the role's defaults. A school's own setting wins over the all-schools setting.</p>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-4">
        <SelectField label="Role" id="b-role" value={role} onChange={setRole} options={cat.builtin_roles.map((r) => ({ value: r.role, label: r.label }))} />
        <SelectField label="Applies to" id="b-school" value={school} onChange={setSchool} placeholder="Every school" options={(schools.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
        <TextField label="Why (kept in the audit log)" id="b-note" value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      <PermissionGrid cat={cat} selected={wanted} defaults={defaults} onToggle={(f) => setWanted(toggled(wanted, f))} />
      <div className="flex items-center gap-3 mt-4">
        <Button onClick={submit} disabled={save.isPending || !role}>Save changes</Button>
        <Button variant="secondary" onClick={() => setWanted(new Set(defaults))}>Back to defaults</Button>
        {msg && <span role="status" className="text-sm">{msg}</span>}
      </div>
    </Card>
  );
}

function CustomTab({ cat }: { cat: PermissionCatalog }) {
  const save = useSavePlatformRole();
  const del = useDeletePlatformRole();
  const [editing, setEditing] = useState<PlatformRole | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [perms, setPerms] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState("");
  function edit(r: PlatformRole | null) { setEditing(r); setName(r?.name ?? ""); setDesc(r?.description ?? ""); setPerms(new Set(r?.permissions ?? [])); setMsg(""); }
  async function run(fn: () => Promise<unknown>, ok: string) { setMsg(""); try { await fn(); setMsg(ok); } catch (x) { setMsg(errorMessage(x)); } }
  return (
    <div className="space-y-4">
      <Card>
        <ul className="divide-y divide-ink/10">
          {cat.platform_roles.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span><strong>{r.name}</strong>{!r.is_active && <em className="text-ink/50"> (off)</em>} · {r.permissions.length} permissions · used by {r.users} account{r.users === 1 ? "" : "s"}<br /><span className="text-ink/60">{r.description}</span></span>
              <span className="flex gap-2">
                <Button variant="secondary" onClick={() => edit(r)}>Edit</Button>
                <Button variant="secondary" onClick={() => run(() => save.mutateAsync({ ...r, is_active: !r.is_active }), "Updated.")}>{r.is_active ? "Switch off" : "Switch on"}</Button>
                <Button variant="secondary" onClick={() => run(() => del.mutateAsync(r.id), "Deleted.")}>Delete</Button>
              </span>
            </li>
          ))}
          {!cat.platform_roles.length && <li className="py-2 text-sm text-ink/60">No custom roles yet.</li>}
        </ul>
      </Card>
      <Card>
        <h2 className="font-display text-xl mb-2">{editing ? `Edit ${editing.name}` : "New role"}</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
          <TextField label="Name" id="c-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Exams Officer" />
          <TextField label="Description" id="c-desc" value={desc} onChange={(e) => setDesc(e.target.value)} />
        </div>
        <PermissionGrid cat={cat} selected={perms} onToggle={(f) => setPerms(toggled(perms, f))} />
        <div className="flex items-center gap-3 mt-4">
          <Button disabled={!name.trim() || save.isPending} onClick={() => run(async () => { await save.mutateAsync({ id: editing?.id, name, description: desc, permissions: [...perms], is_active: editing?.is_active ?? true }); edit(null); }, "Saved.")}>{editing ? "Save role" : "Create role"}</Button>
          {editing && <Button variant="secondary" onClick={() => edit(null)}>Cancel</Button>}
          {msg && <span role="status" className="text-sm">{msg}</span>}
        </div>
      </Card>
    </div>
  );
}

/** Every school on the platform: create one (with its first administrator) and open any of them. */
function SchoolsTab() {
  const schools = useSchools();
  const create = useCreateSchool();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [adminUser, setAdminUser] = useState("");
  const [adminPass, setAdminPass] = useState("");
  const [msg, setMsg] = useState("");
  const [given, setGiven] = useState<{ school: string; code: string; username: string; password: string | null } | null>(null);
  const [opening, setOpening] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setMsg(""); setGiven(null);
    try {
      const made = await create.mutateAsync({
        name: name.trim(), short_code: code.trim().toLowerCase(),
        ...(adminUser.trim() ? { admin: { username_or_phone: adminUser.trim(), ...(adminPass ? { password: adminPass } : {}) } } : {}),
      });
      setName(""); setCode(""); setAdminUser(""); setAdminPass("");
      setMsg(`${made.name} was created.`);
      if (made.first_admin) setGiven({ school: made.name, code: made.short_code, username: made.first_admin.username_or_phone, password: made.first_admin.temporary_password });
    } catch (x) { setMsg(errorMessage(x)); }
  }
  async function open(id: string) {
    setOpening(id); setMsg("");
    try { await openSchool(id); navigate("/"); } catch (x) { setMsg(errorMessage(x)); setOpening(""); }
  }

  return (
    <div className="space-y-4">
      <Card>
        <h2 className="font-display text-lg font-medium text-ink mb-1">Schools</h2>
        <p className="text-sm text-ink/60 mb-3">Open a school to work inside it as the platform administrator (set-up, support, checking a report). The visit lasts one hour, is recorded in the platform audit log, and shows in the school's own audit log.</p>
        {schools.isLoading && <p className="text-ink/50 text-sm">Loading…</p>}
        {schools.isError && <p role="alert" className="text-sm text-stamp">Could not load the schools.</p>}
        {schools.data && schools.data.length === 0 && <p className="text-sm text-ink/60">No schools yet. Create the first one below.</p>}
        <ul className="divide-y divide-ink/10">
          {(schools.data ?? []).map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm" data-testid="school-row">
              <span><strong>{s.name}</strong> · <span className="font-data text-ink/60">{s.short_code}</span>{s.status && s.status !== "active" ? <em className="text-stamp"> · {s.status}</em> : null}</span>
              <Button variant="secondary" disabled={opening !== ""} onClick={() => open(s.id)} aria-label={`Open ${s.name}`}>{opening === s.id ? "Opening…" : "Open"}</Button>
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="font-display text-lg font-medium text-ink mb-1">Create a school</h2>
        <p className="text-sm text-ink/60 mb-3">The school code is what its staff type when they sign in. Add the first administrator so the school can sign in and set itself up; leave the password empty to have one made for you.</p>
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <TextField label="School name" id="s-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={255} />
          <TextField label="School code (letters, numbers, dashes)" id="s-code" value={code} onChange={(e) => setCode(e.target.value)} required maxLength={32} pattern="[A-Za-z0-9_-]+" />
          <TextField label="First administrator: username or phone" id="s-admin" value={adminUser} onChange={(e) => setAdminUser(e.target.value)} maxLength={32} />
          <TextField label="Password (optional)" id="s-pass" type="password" autoComplete="new-password" value={adminPass} onChange={(e) => setAdminPass(e.target.value)} />
          <div className="md:col-span-2"><Button type="submit" disabled={create.isPending || !name.trim() || !code.trim()}>{create.isPending ? "Creating…" : "Create school"}</Button></div>
        </form>
        {msg && <p role="status" className="text-sm mt-3">{msg}</p>}
        {given && (
          <div role="status" className="mt-3 border border-marigold/60 bg-marigold/10 rounded-sm p-3 text-sm" data-testid="first-admin-card">
            <p><strong>{given.school}</strong> can now sign in with school code <span className="font-data">{given.code}</span> and username <span className="font-data">{given.username}</span>.</p>
            {given.password
              ? <p className="mt-1">Temporary password (shown only now): <span className="font-data font-semibold" data-testid="temp-password">{given.password}</span></p>
              : <p className="mt-1">They sign in with the password you chose.</p>}
          </div>
        )}
      </Card>
    </div>
  );
}

function ApprovalsTab() {
  const schools = useSchools();
  const [school, setSchool] = useState("");
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState("");
  const sw = useSwitches(school);
  const set = useSetSwitch(school);
  async function flip(action: string, enabled: boolean) {
    setMsg("");
    try { await set.mutateAsync({ action, enabled, reason }); setReason(""); setMsg("Saved."); } catch (x) { setMsg(errorMessage(x)); }
  }
  return (
    <Card>
      <p className="text-sm text-ink/60 mb-3">Switch approval on or off for one action at one school, when the school asks. A reason is required and is kept in the audit logs. The school chooses who approves; this only decides whether approval is needed at all.</p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4">
        <SelectField label="School" id="a-school" value={school} onChange={setSchool} placeholder="Choose a school" options={(schools.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
        <TextField label="Reason (the school's request or ticket)" id="a-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      <ul className="divide-y divide-ink/10">
        {(sw.data ?? []).map((s) => (
          <li key={s.key} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{s.label}</strong> · {s.enabled ? "approval on" : "approval off"}{s.explicit ? "" : " (default)"}{s.reason ? <><br /><span className="text-ink/60">Last reason: {s.reason}</span></> : null}</span>
            <Button variant="secondary" disabled={!reason.trim() || set.isPending} onClick={() => flip(s.key, !s.enabled)}>{s.enabled ? "Switch off" : "Switch on"}</Button>
          </li>
        ))}
      </ul>
      {msg && <p role="status" className="text-sm mt-2">{msg}</p>}
    </Card>
  );
}

export function PlatformPage() {
  const cat = usePermissionCatalog();
  const [tab, setTab] = useState<Tab>("schools");
  const tabs: [Tab, string][] = [["schools", "Schools"], ["builtin", "Role permissions"], ["custom", "Custom roles"], ["approvals", "Approval switches"]];
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Platform</h1>
      <p className="text-ink/60 text-sm mb-4 max-w-3xl">Schools, roles, permissions and approval switches for every school. Every change is recorded with who made it and why.</p>
      <div role="tablist" className="flex gap-2 mb-4">
        {tabs.map(([t, label]) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`px-3 py-1.5 text-sm rounded-sm border ${tab === t ? "bg-ink text-white border-ink" : "border-ink/20"}`}>{label}</button>
        ))}
      </div>
      <div className="max-w-5xl">
        {tab === "schools" && <SchoolsTab />}
        {tab !== "schools" && cat.isLoading && <p className="text-ink/50">Loading…</p>}
        {cat.data && tab === "builtin" && <BuiltinTab cat={cat.data} />}
        {cat.data && tab === "custom" && <CustomTab cat={cat.data} />}
        {tab === "approvals" && <ApprovalsTab />}
      </div>
    </AppShell>
  );
}

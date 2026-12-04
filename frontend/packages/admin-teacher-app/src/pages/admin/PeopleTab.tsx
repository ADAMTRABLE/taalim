import { useState } from "react";
import { errorMessage } from "../../lib/queries/util";
import { useAdminUsers, useResetStaffPassword, useRoleCatalog, useUpdateUser } from "../../lib/queries/admin";

export function PeopleTab() {
  const users = useAdminUsers();
  const cat = useRoleCatalog();
  const update = useUpdateUser();
  const reset = useResetStaffPassword();
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [temp, setTemp] = useState<{ user: string; pw: string } | null>(null);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(""); setMsg("");
    try { await fn(); setMsg(ok); } catch (e) { setErr(errorMessage(e)); }
  };
  if (users.isLoading || cat.isLoading) return <p className="text-ink/60">Loading…</p>;
  const roles = cat.data?.staff_roles ?? [];
  const customs = cat.data?.custom_roles ?? [];
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink/60 max-w-2xl">Change someone's role, give them an extra custom role, or switch their access off. A switched-off person keeps their history but cannot sign in. New staff accounts are created from the Staff page.</p>
      {err && <p role="alert" className="text-stamp text-sm">{err}</p>}
      {msg && <p role="status" className="text-chalkboard text-sm">{msg}</p>}
      {temp && (
        <div role="status" className="border border-marigold bg-marigold/10 p-3 text-sm">
          Temporary password for <strong>{temp.user}</strong>: <code className="font-data text-base" data-testid="temp-pw">{temp.pw}</code>. Give it to them in person; it is shown only once.
          <button className="ml-3 underline" onClick={() => setTemp(null)}>Done</button>
        </div>
      )}
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs uppercase text-ink/50 border-b border-ink/10"><th className="py-2">Person</th><th>Role</th><th>Extra role</th><th>Last sign-in</th><th>Status</th><th /></tr></thead>
        <tbody>
          {(users.data ?? []).map((u) => (
            <tr key={u.id} className="border-b border-ink/5">
              <td className="py-2"><div className="font-semibold">{u.name || u.username}</div><div className="text-xs text-ink/50">{u.username}</div></td>
              <td>
                <select aria-label={`Role for ${u.username}`} value={u.role} className="border border-ink/20 px-2 py-1 bg-white"
                  onChange={(e) => run(() => update.mutateAsync({ id: u.id, role: e.target.value }), `Role changed for ${u.username}.`)}>
                  {roles.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                </select>
              </td>
              <td>
                <select aria-label={`Custom role for ${u.username}`} value={u.custom_role ?? ""} className="border border-ink/20 px-2 py-1 bg-white"
                  onChange={(e) => run(() => update.mutateAsync({ id: u.id, custom_role: e.target.value || null }), `Extra role updated for ${u.username}.`)}>
                  <option value="">None</option>
                  {customs.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </td>
              <td className="text-ink/60">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}</td>
              <td>{u.is_active ? <span className="text-chalkboard">Active</span> : <span className="text-stamp">Switched off</span>}</td>
              <td className="text-right whitespace-nowrap">
                <button className="underline mr-3" onClick={() => run(() => update.mutateAsync({ id: u.id, is_active: !u.is_active }), u.is_active ? `${u.username} switched off.` : `${u.username} switched on.`)}>{u.is_active ? "Switch off" : "Switch on"}</button>
                <button className="underline" onClick={() => run(async () => { const r = await reset.mutateAsync(u.id); setTemp({ user: u.username, pw: r.temporary_password }); }, `Password reset for ${u.username}.`)}>Reset password</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

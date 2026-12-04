import { useState } from "react";
import { errorMessage } from "../../lib/queries/util";
import { useDeleteRole, useRoleCatalog, useSaveRole, type CustomRoleRow } from "../../lib/queries/admin";

const LETTER: Record<string, string> = { view: "V", create: "C", edit: "E", approve: "A", delete: "D", export: "X" };

export function RolesTab() {
  const cat = useRoleCatalog();
  const save = useSaveRole();
  const del = useDeleteRole();
  const [editing, setEditing] = useState<{ id?: string; name: string; permissions: string[] } | null>(null);
  const [err, setErr] = useState("");
  if (cat.isLoading || !cat.data) return <p className="text-ink/60">Loading…</p>;
  const { modules, actions, flags, builtin_roles, custom_roles } = cat.data;
  const have = new Set(flags.map((f) => f.key));

  const toggle = (key: string) => setEditing((e) => e && ({ ...e, permissions: e.permissions.includes(key) ? e.permissions.filter((p) => p !== key) : [...e.permissions, key] }));
  const submit = async () => {
    if (!editing) return;
    setErr("");
    try { await save.mutateAsync(editing); setEditing(null); } catch (e) { setErr(errorMessage(e)); }
  };
  const remove = async (r: CustomRoleRow) => {
    setErr("");
    try { await del.mutateAsync(r.id); } catch (e) { setErr(errorMessage(e)); }
  };
  return (
    <div className="space-y-8">
      {err && <p role="alert" className="text-stamp text-sm">{err}</p>}
      <section>
        <div className="flex items-center justify-between mb-2">
          <h2 className="font-display text-xl">Custom roles</h2>
          <button className="px-3 py-1.5 bg-chalkboard text-white text-sm" onClick={() => setEditing({ name: "", permissions: [] })}>New role</button>
        </div>
        <p className="text-sm text-ink/60 mb-3">For jobs the standard roles don't cover, such as a sports coordinator or a school nurse. Pick exactly what the role may do, then assign it to people under People &amp; access.</p>
        {custom_roles.length === 0 && <p className="text-sm text-ink/50">No custom roles yet.</p>}
        <ul className="divide-y divide-ink/10">
          {custom_roles.map((r) => (
            <li key={r.id} className="py-2 flex items-center justify-between gap-4">
              <div><span className="font-semibold">{r.name}</span> <span className="text-xs text-ink/50">· {r.permissions.length} permissions · {r.users} people</span></div>
              <div className="text-sm"><button className="underline mr-3" onClick={() => setEditing({ id: r.id, name: r.name, permissions: r.permissions })}>Edit</button><button className="underline text-stamp" onClick={() => remove(r)}>Delete</button></div>
            </li>
          ))}
        </ul>
        {editing && (
          <div className="mt-4 border border-ink/15 p-4 bg-white/60" role="group" aria-label="Role editor">
            <label className="block text-sm mb-3">Role name
              <input aria-label="Role name" className="block mt-1 border border-ink/20 px-2 py-1 w-72" value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
            </label>
            <table className="text-sm mb-3">
              <thead><tr className="text-xs uppercase text-ink/50"><th className="text-left pr-6">Area</th>{actions.map((a) => <th key={a.key} className="px-2">{a.label}</th>)}</tr></thead>
              <tbody>
                {modules.map((m) => (
                  <tr key={m.key} className="border-t border-ink/5">
                    <td className="py-1 pr-6">{m.label}</td>
                    {actions.map((a) => { const k = `${m.key}.${a.key}`; return (
                      <td key={a.key} className="text-center">{have.has(k) ? <input type="checkbox" aria-label={k} checked={editing.permissions.includes(k)} onChange={() => toggle(k)} /> : null}</td>
                    ); })}
                  </tr>
                ))}
              </tbody>
            </table>
            <button className="px-3 py-1.5 bg-chalkboard text-white text-sm mr-2" disabled={save.isPending} onClick={submit}>Save role</button>
            <button className="underline text-sm" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        )}
      </section>
      <section>
        <h2 className="font-display text-xl mb-2">What the standard roles can do</h2>
        <p className="text-sm text-ink/60 mb-3">Read-only. These are fixed by the system so that the same job means the same thing in every school.</p>
        <div className="overflow-x-auto">
          <table className="text-xs">
            <thead><tr className="text-left text-ink/50 uppercase"><th className="pr-4 py-1">Role</th>{modules.map((m) => <th key={m.key} className="px-2">{m.label}</th>)}</tr></thead>
            <tbody>
              {builtin_roles.map((b) => (
                <tr key={b.role} className="border-t border-ink/5">
                  <td className="pr-4 py-1 font-semibold whitespace-nowrap">{b.label}</td>
                  {modules.map((m) => <td key={m.key} className="px-2 text-center font-data">{actions.filter((a) => b.grants.includes(`${m.key}.${a.key}`)).map((a) => LETTER[a.key] ?? "?").join("") || "·"}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-ink/50 mt-2">V view · C create · E edit · A approve · D delete · X export.</p>
      </section>
    </div>
  );
}

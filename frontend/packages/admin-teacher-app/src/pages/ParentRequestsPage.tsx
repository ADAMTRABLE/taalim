import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { SelectField } from "../components/ui/Field";
import { useParentRequests, useResolveRequest, type Issued } from "../lib/queries/parentRequests";
import { errorMessage } from "../lib/queries/util";

export function ParentRequestsPage() {
  const [status, setStatus] = useState("open");
  const list = useParentRequests(status);
  const resolve = useResolveRequest();
  const [issued, setIssued] = useState<Issued | null>(null);
  const [declining, setDeclining] = useState<string | null>(null);
  const [note, setNote] = useState("");

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Parent requests</h1>
      <p className="text-ink/60 text-sm mb-6">Parents who are locked out or want a new phone number ask here. Check you are dealing with the right person before you approve.</p>
      {issued && (
        <div role="status" className="mb-4 rounded border border-marigold/40 bg-marigold/10 px-4 py-3 text-sm">
          <p className="font-semibold text-ink">{issued.password ? "Give the parent these details now. The password is not shown again." : "Phone number changed."}</p>
          <p className="mt-1 font-data">Login: {issued.username}</p>
          {issued.password && <p className="font-data">Temporary password: {issued.password}</p>}
          {issued.password && <p className="text-xs text-ink/60 mt-1">They must choose their own password the first time they sign in.</p>}
          <button className="mt-2 underline text-xs" onClick={() => setIssued(null)}>I have noted it</button>
        </div>
      )}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <SelectField label="Status" id="pr-status" value={status} onChange={setStatus} placeholder="Any status"
          options={[{ value: "open", label: "open" }, { value: "done", label: "done" }, { value: "rejected", label: "declined" }]} />
      </div>
      {resolve.error && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(resolve.error)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-4 py-3">Parent</th><th className="px-4 py-3">Request</th><th className="px-4 py-3">Children</th><th className="px-4 py-3">Status</th><th />
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {list.data?.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-3">{r.guardian_name}<div className="font-data text-xs text-ink/50">{r.guardian_phone}</div></td>
                <td className="px-4 py-3">{r.kind_label}{r.new_phone ? <div className="font-data text-xs text-ink/60">to {r.new_phone}</div> : null}</td>
                <td className="px-4 py-3">{r.children || "—"}</td>
                <td className="px-4 py-3">{r.status_label}{r.handled_note ? <div className="text-xs text-ink/50">{r.handled_note}</div> : null}</td>
                <td className="px-4 py-3 text-right whitespace-nowrap">
                  {r.status === "open" && (declining === r.id ? (
                    <form className="flex gap-2 justify-end" onSubmit={(e) => { e.preventDefault(); resolve.mutate({ id: r.id, approve: false, note }, { onSuccess: () => setDeclining(null) }); }}>
                      <input aria-label="Reason" required value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason" className="border border-ink/20 rounded-sm px-2 py-1 text-xs" />
                      <button className="text-xs text-stamp underline" type="submit">Confirm</button>
                      <button className="text-xs underline" type="button" onClick={() => setDeclining(null)}>Cancel</button>
                    </form>
                  ) : (
                    <>
                      <button className="text-xs text-chalkboard underline mr-3" onClick={() => resolve.mutate({ id: r.id, approve: true }, { onSuccess: setIssued })}>
                        {r.kind === "password_reset" ? "Issue temporary password" : "Approve change"}
                      </button>
                      <button className="text-xs text-stamp underline" onClick={() => { setDeclining(r.id); setNote(""); }}>Decline</button>
                    </>
                  ))}
                </td>
              </tr>
            ))}
            {list.data?.length === 0 && <tr><td colSpan={5} className="px-4 py-6 text-ink/50">Nothing here.</td></tr>}
          </tbody>
        </table>
      </Card>
    </AppShell>
  );
}

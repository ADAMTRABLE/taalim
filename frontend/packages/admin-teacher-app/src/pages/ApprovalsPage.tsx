import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { APPROVAL_SETUP_ROLES } from "../lib/roles";
import { errorMessage } from "../lib/queries/util";
import { useCancelRequest, useCatalogue, useDecide, useRequests, useSaveChain, type ApprovalAction, type Catalogue, type ChainStep, type Scope } from "../lib/queries/approvals";

type Tab = Scope | "setup";
const STATUS: Record<string, string> = { pending: "Waiting", executed: "Done", rejected: "Rejected", cancelled: "Cancelled", failed: "Approved, could not be done" };

function roleLabel(cat: Catalogue | undefined, token: string) {
  return cat?.roles.find((r) => r.value === token)?.label ?? cat?.platform_roles.find((r) => r.value === token)?.label ?? token;
}

function RequestList({ scope, cat }: { scope: Scope; cat?: Catalogue }) {
  const q = useRequests(scope);
  const decide = useDecide();
  const cancel = useCancelRequest();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  async function act(fn: () => Promise<unknown>) { setErr(""); try { await fn(); } catch (x) { setErr(errorMessage(x)); } }
  if (q.isLoading) return <p className="text-ink/50">Loading…</p>;
  if (!q.data?.length) return <p className="text-sm text-ink/60">{scope === "to_approve" ? "Nothing is waiting for you." : "No requests."}</p>;
  return (
    <div className="space-y-3">
      {err && <p role="alert" className="text-sm text-stamp">{err}</p>}
      {q.data.map((r) => (
        <Card key={r.id}>
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <strong>{r.summary}</strong>
            <span className={`text-xs font-semibold uppercase ${r.status === "pending" ? "text-marigold" : r.status === "executed" ? "text-chalkboard-light" : "text-stamp"}`}>{STATUS[r.status]}</span>
          </div>
          <p className="text-xs text-ink/60 mt-1">Asked by {r.requested_by} · step {Math.min(r.step + 1, r.steps)} of {r.steps}{r.status === "pending" ? ` · waiting for ${r.waiting_for.map((t) => roleLabel(cat, t)).join(" or ")}` : ""}</p>
          {r.error && <p className="text-sm text-stamp mt-1">{r.error}</p>}
          {r.status === "pending" && (
            <div className="flex flex-wrap items-center gap-2 mt-3">
              {scope === "to_approve" && (
                <>
                  <input aria-label={`Note for ${r.summary}`} placeholder="Note (needed to reject)" className="border border-ink/20 rounded-sm px-2 py-1.5 text-sm" value={notes[r.id] ?? ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
                  <Button onClick={() => act(() => decide.mutateAsync({ id: r.id, approve: true, note: notes[r.id] }))}>Approve</Button>
                  <Button variant="secondary" onClick={() => act(() => decide.mutateAsync({ id: r.id, approve: false, note: notes[r.id] }))}>Reject</Button>
                </>
              )}
              {scope === "mine" && <Button variant="secondary" onClick={() => act(() => cancel.mutateAsync(r.id))}>Cancel request</Button>}
            </div>
          )}
        </Card>
      ))}
    </div>
  );
}

function ChainEditor({ action, cat }: { action: ApprovalAction; cat: Catalogue }) {
  const save = useSaveChain();
  const [chain, setChain] = useState<ChainStep[]>(action.chain);
  const [err, setErr] = useState("");
  const options = [...cat.roles, ...cat.platform_roles];
  const setStep = (i: number, role: string) => setChain(chain.map((s, j) => (j === i ? { roles: [role] } : s)));
  return (
    <Card>
      <div className="flex flex-wrap justify-between gap-2">
        <div><strong>{action.label}</strong><p className="text-sm text-ink/60">{action.description}</p></div>
        <span className={`text-xs font-semibold uppercase ${action.enabled ? "text-chalkboard-light" : "text-ink/50"}`}>{action.enabled ? "Approval on" : "Approval off"}</span>
      </div>
      <ol className="mt-3 space-y-2">
        {chain.map((s, i) => (
          <li key={i} className="flex items-center gap-2 text-sm">
            <span className="w-14 text-ink/60">Step {i + 1}</span>
            <select aria-label={`Approver for step ${i + 1}`} className="border border-ink/20 rounded-sm px-2 py-1.5 bg-white" value={s.roles[0]} onChange={(e) => setStep(i, e.target.value)}>
              {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            {chain.length > 1 && <Button variant="secondary" onClick={() => setChain(chain.filter((_, j) => j !== i))}>Remove</Button>}
          </li>
        ))}
      </ol>
      <div className="flex gap-2 mt-3">
        {chain.length < 4 && <Button variant="secondary" onClick={() => setChain([...chain, { roles: [options[0].value] }])}>Add a step</Button>}
        <Button onClick={async () => { setErr(""); try { await save.mutateAsync({ key: action.key, chain }); } catch (x) { setErr(errorMessage(x)); } }}>Save approvers</Button>
      </div>
      {err && <p role="alert" className="text-sm text-stamp mt-2">{err}</p>}
      {!action.enabled && <p className="text-xs text-ink/50 mt-2">Approval is switched off for this action, so it happens straight away. Ask your platform administrator to switch it on.</p>}
    </Card>
  );
}

export function ApprovalsPage() {
  const cat = useCatalogue();
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const canSetup = APPROVAL_SETUP_ROLES.includes(role ?? "");
  const [tab, setTab] = useState<Tab>("to_approve");
  const tabs: [Tab, string][] = [["to_approve", "Waiting for me"], ["mine", "My requests"], ["all", "Everyone's"], ...(canSetup ? [["setup", "Who approves what"] as [Tab, string]] : [])];
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Approvals</h1>
      <p className="text-ink/60 text-sm mb-4 max-w-3xl">Some actions need sign-off before they happen. Your school chooses who approves each one and in what order; the platform administrator switches approval on or off for an action when you ask.</p>
      <div role="tablist" className="flex gap-2 mb-4">
        {tabs.map(([t, label]) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`px-3 py-1.5 text-sm rounded-sm border ${tab === t ? "bg-ink text-white border-ink" : "border-ink/20"}`}>{label}</button>
        ))}
      </div>
      <div className="max-w-4xl">
        {tab !== "setup" && <RequestList scope={tab} cat={cat.data} />}
        {tab === "setup" && cat.data && (
          <div className="space-y-3">
            {cat.data.actions.map((a) => <ChainEditor key={`${a.key}-${JSON.stringify(a.chain)}`} action={a} cat={cat.data} />)}
            {cat.data.built_in.length > 0 && (
              <Card>
                <strong>Approvals with their own built-in flow</strong>
                <ul className="text-sm text-ink/70 mt-2 space-y-1">{cat.data.built_in.map((b) => <li key={b.key}>{b.label}: {b.note}</li>)}</ul>
              </Card>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}

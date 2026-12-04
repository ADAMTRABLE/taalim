import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { errorMessage } from "../lib/queries/util";
import { useDecideRemark, useRemarkRequests } from "../lib/queries/termRules";

const APPROVERS = ["school_admin", "head_teacher"];

export function RemarkRequestsPage() {
  const q = useRemarkRequests();
  const decide = useDecideRemark();
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const canDecide = APPROVERS.includes(role ?? "");
  const [notes, setNotes] = useState<Record<string, string>>({});

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium mb-1">Re-mark requests</h1>
      <p className="text-ink/60 text-sm mb-6">Marks of a closed term change only through an approved request. Teachers ask from the Marks page; the head teacher or administrator decides here.</p>
      {q.isLoading && <p className="text-ink/50">Loading…</p>}
      <div className="space-y-3">
        {q.data?.map((r) => (
          <Card key={r.id}>
            <div className="flex flex-wrap justify-between gap-2 text-sm">
              <div><strong>{r.pupil_name}</strong> · {r.subject} · {r.assessment_name} · {r.term}</div>
              <span className={`text-xs font-semibold uppercase ${r.status === "requested" ? "text-marigold" : r.status === "approved" ? "text-chalkboard-light" : "text-stamp"}`}>{r.status}</span>
            </div>
            <p className="text-sm mt-1">Mark {r.old_score ?? "—"} → <span className="font-data">{r.new_score}</span> · asked by {r.requested_by}</p>
            <p className="text-sm text-ink/70">Reason: {r.reason}</p>
            {r.status !== "requested" && <p className="text-xs text-ink/50 mt-1">{r.decided_by}{r.decision_note ? ` — ${r.decision_note}` : ""}</p>}
            {r.status === "requested" && canDecide && (
              <div className="flex flex-wrap items-center gap-2 mt-3">
                <input aria-label={`Note for ${r.pupil_name}`} placeholder="Note (needed to decline)" className="border border-ink/20 rounded-sm px-2 py-1.5 text-sm" value={notes[r.id] ?? ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
                <Button onClick={() => decide.mutate({ id: r.id, approve: true, note: notes[r.id] })}>Approve</Button>
                <Button variant="secondary" onClick={() => decide.mutate({ id: r.id, approve: false, note: notes[r.id] })}>Decline</Button>
              </div>
            )}
          </Card>
        ))}
        {q.data?.length === 0 && <p className="text-sm text-ink/40">No re-mark requests.</p>}
      </div>
      {decide.error && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(decide.error)}</p>}
    </AppShell>
  );
}

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { api } from "../lib/apiClient";
import { errorMessage, unwrap } from "../lib/queries/util";

/* eslint-disable @typescript-eslint/no-explicit-any */
const A = api as any;
interface Row { id: string; pupil_name: string; parent: string; phone: string; topic: string; message: string; reply: string; replied_by: string }

/** Parents' comments on fees, attendance and marks. Each role sees only the topics it answers. */
export function ParentCommentsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["parent-comments"], refetchOnMount: "always", queryFn: () => unwrap(A.GET("/api/v1/guardians/feedback/")) as Promise<Row[]> });
  const reply = useMutation({
    mutationFn: (v: { id: string; reply: string }) => unwrap(A.POST("/api/v1/guardians/feedback/{id}/reply/", { params: { path: { id: v.id } }, body: { reply: v.reply } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["parent-comments"] }),
  });
  const [text, setText] = useState<Record<string, string>>({});
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium mb-1">Parent comments</h1>
      <p className="text-ink/60 text-sm mb-6">Fees comments go to the bursar, attendance and marks to the teachers of that class, everything to the head teacher.</p>
      <div className="space-y-3 max-w-3xl">
        {q.data?.map((r) => (
          <Card key={r.id}>
            <div className="text-sm flex justify-between gap-2"><span><strong>{r.parent}</strong> about {r.pupil_name}</span><span className="uppercase text-xs font-semibold text-ink/50">{r.topic}</span></div>
            <p className="text-sm mt-1">{r.message}</p>
            {r.reply ? <p className="text-sm text-chalkboard-light mt-2">Replied by {r.replied_by}: {r.reply}</p> : (
              <div className="flex gap-2 mt-3">
                <input aria-label={`Reply to ${r.parent}`} className="flex-1 border border-ink/20 rounded-sm px-2 py-1.5 text-sm" value={text[r.id] ?? ""} onChange={(e) => setText({ ...text, [r.id]: e.target.value })} />
                <Button onClick={() => reply.mutate({ id: r.id, reply: text[r.id] ?? "" })}>Reply</Button>
              </div>
            )}
          </Card>
        ))}
        {q.data?.length === 0 && <p className="text-sm text-ink/40">No parent comments.</p>}
        {reply.error && <p role="alert" className="text-sm text-stamp">{errorMessage(reply.error)}</p>}
      </div>
    </AppShell>
  );
}

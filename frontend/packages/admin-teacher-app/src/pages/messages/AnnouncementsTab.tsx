import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { useClassLevels } from "../../lib/queries/academics";
import { useAnnouncements, useCreateAnnouncement, useDeleteAnnouncement } from "../../lib/queries/communication";
import { errorMessage } from "../../lib/queries/util";

const todayIso = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time

export function AnnouncementsTab() {
  const list = useAnnouncements();
  const levels = useClassLevels();
  const create = useCreateAnnouncement();
  const del = useDeleteAnnouncement();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [scope, setScope] = useState("school");
  const [level, setLevel] = useState("");
  const [publish, setPublish] = useState(todayIso());
  const [expiry, setExpiry] = useState("");
  const levelName = new Map((levels.data ?? []).map((l) => [l.id, l.name]));

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate(
      { title: title.trim(), body: body.trim(), audience_scope: scope as "school" | "class", class_level: scope === "class" ? level : null, publish_date: publish, expiry_date: expiry || null },
      { onSuccess: () => { setTitle(""); setBody(""); setExpiry(""); } },
    );
  }

  const today = todayIso();
  const state = (a: { publish_date: string; expiry_date?: string | null }) =>
    a.publish_date > today ? "Scheduled" : a.expiry_date && a.expiry_date < today ? "Expired" : "Showing";

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <Card>
        <h2 className="font-display text-xl font-medium text-ink mb-1">New notice</h2>
        <p className="text-sm text-ink/60 mb-4">Parents see it in the Parent Portal between the publish and expiry dates. No SMS is sent.</p>
        <form onSubmit={submit} className="space-y-4">
          <TextField label="Title" id="ann-title" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
          <div>
            <label htmlFor="ann-body" className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">Notice</label>
            <textarea id="ann-body" rows={4} value={body} onChange={(e) => setBody(e.target.value)} required
              className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold" />
          </div>
          <SelectField label="For" id="ann-scope" value={scope} onChange={setScope} options={[{ value: "school", label: "The whole school" }, { value: "class", label: "One class level" }]} />
          {scope === "class" && (
            <SelectField label="Class level" id="ann-level" value={level} onChange={setLevel} required placeholder="Choose…" options={(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))} />
          )}
          <div className="grid grid-cols-2 gap-3">
            <TextField label="Show from" id="ann-publish" type="date" value={publish} onChange={(e) => setPublish(e.target.value)} required />
            <TextField label="Hide after (optional)" id="ann-expiry" type="date" value={expiry} min={publish} onChange={(e) => setExpiry(e.target.value)} />
          </div>
          {create.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(create.error)}</p>}
          <Button type="submit" disabled={create.isPending || !title.trim() || !body.trim() || (scope === "class" && !level)}>{create.isPending ? "Posting…" : "Post notice"}</Button>
        </form>
      </Card>
      <div>
        <h2 className="font-display text-xl font-medium text-ink mb-4">Notices</h2>
        {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {list.data?.length === 0 && <p className="text-sm text-ink/40">No notices yet.</p>}
        <ul className="space-y-3">
          {list.data?.map((a) => (
            <li key={a.id}>
              <Card className="py-4">
                <div className="flex justify-between gap-3">
                  <h3 className="font-semibold text-ink">{a.title}</h3>
                  <span className="text-xs font-semibold uppercase tracking-wide text-ink/50">{state(a)}</span>
                </div>
                <p className="text-sm text-ink/80 mt-1 whitespace-pre-wrap">{a.body}</p>
                <p className="text-xs text-ink/50 mt-2">
                  {a.audience_scope === "school" ? "Whole school" : levelName.get(a.class_level ?? "") ?? "A class"} · from {a.publish_date}{a.expiry_date ? ` to ${a.expiry_date}` : ""}
                </p>
                <button className="text-xs text-stamp underline underline-offset-2 mt-2" disabled={del.isPending}
                  onClick={() => { if (window.confirm(`Delete “${a.title}”? Parents will stop seeing it.`)) del.mutate(a.id); }}>
                  Delete
                </button>
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { useClassOptions } from "../../lib/classOptions";
import { useSubjects, useTerms } from "../../lib/queries/academics";
import { useCreateHomework, useHomework } from "../../lib/queries/communication";
import { errorMessage } from "../../lib/queries/util";

export function HomeworkTab() {
  const list = useHomework();
  const terms = useTerms();
  const subjects = useSubjects();
  const { options } = useClassOptions();
  const create = useCreateHomework();
  const [term, setTerm] = useState("");
  const [classKey, setClassKey] = useState("");
  const [subject, setSubject] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  const subjectName = new Map((subjects.data ?? []).map((s) => [s.id, s.name]));
  const className = new Map(options.map((o) => [o.stream ?? o.classLevel, o.label]));

  function submit(e: FormEvent) {
    e.preventDefault();
    const opt = options.find((o) => o.value === classKey);
    create.mutate(
      { term, subject, title: title.trim(), description: description.trim(), due_date: due, stream: opt?.stream ?? null, class_level: opt?.stream ? null : opt?.classLevel ?? null },
      { onSuccess: () => { setTitle(""); setDescription(""); } },
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <Card>
        <h2 className="font-display text-xl font-medium text-ink mb-1">Set homework</h2>
        <p className="text-sm text-ink/60 mb-4">Teachers can set homework only for subjects and classes they are assigned to.</p>
        <form onSubmit={submit} className="space-y-4">
          <SelectField label="Term" id="hw-term" value={term} onChange={setTerm} required placeholder="Choose…" options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <SelectField label="Class" id="hw-class" value={classKey} onChange={setClassKey} required placeholder="Choose…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
          <SelectField label="Subject" id="hw-subject" value={subject} onChange={setSubject} required placeholder="Choose…" options={(subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }))} />
          <TextField label="Title" id="hw-title" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
          <div>
            <label htmlFor="hw-desc" className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">Instructions (optional)</label>
            <textarea id="hw-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)}
              className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold" />
          </div>
          <TextField label="Due date" id="hw-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} required />
          {create.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(create.error)}</p>}
          <Button type="submit" disabled={create.isPending || !term || !classKey || !subject || !title.trim() || !due}>{create.isPending ? "Posting…" : "Post homework"}</Button>
        </form>
      </Card>
      <div>
        <h2 className="font-display text-xl font-medium text-ink mb-4">Homework set</h2>
        {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {list.data?.length === 0 && <p className="text-sm text-ink/40">No homework yet.</p>}
        <ul className="space-y-3">
          {list.data?.map((h) => (
            <li key={h.id}>
              <Card className="py-4">
                <div className="flex justify-between gap-3">
                  <h3 className="font-semibold text-ink">{h.title}</h3>
                  <span className="text-xs text-ink/50">due {h.due_date}</span>
                </div>
                <p className="text-xs text-ink/50">{subjectName.get(h.subject) ?? "Subject"} · {className.get(h.stream ?? h.class_level ?? "") ?? "Class"}</p>
                {h.description && <p className="text-sm text-ink/80 mt-1 whitespace-pre-wrap">{h.description}</p>}
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

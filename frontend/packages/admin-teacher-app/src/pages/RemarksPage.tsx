import { useEffect, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { SelectField, TextField } from "../components/ui/Field";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { useClassOptions } from "../lib/classOptions";
import { EXAM_SETUP_ROLES, canSee } from "../lib/roles";
import { useTerms } from "../lib/queries/academics";
import { CONDUCT, usePhrases, useRemarks, useSaveRemark, useSetNextTerm, type Phrase, type RemarkRow } from "../lib/queries/remarks";
import { errorMessage } from "../lib/queries/util";

export function RemarksPage() {
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const isHead = canSee(role, EXAM_SETUP_ROLES);
  const terms = useTerms(); const { options } = useClassOptions();
  const [termId, setTermId] = useState(""); const [classKey, setClassKey] = useState("");
  useEffect(() => { if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, termId]);
  const cls = options.find((o) => o.value === classKey);
  const data = useRemarks(termId, cls?.stream, cls?.stream ? undefined : cls?.classLevel);
  const phrases = usePhrases();
  const setNext = useSetNextTerm();
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Report card comments</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-3xl">The class teacher writes the class comment and conduct. The head teacher writes the head teacher’s comment. Comments are copied onto the report card when it is published, and cannot be changed afterwards.</p>
      <div className="max-w-5xl space-y-4">
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <SelectField label="Term" id="rm-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
            <SelectField label="Class" id="rm-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
            {isHead && termId && (
              <TextField label="Next term begins" id="rm-next" type="date" value={data.data?.next_term_begins ?? ""} onChange={(e) => setNext.mutate({ term: termId, date: e.target.value || null })} />
            )}
          </div>
          {setNext.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(setNext.error)}</p>}
        </Card>
        {data.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(data.error)}</p>}
        {data.data?.pupils.map((p) => <PupilRemark key={p.pupil} row={p} term={termId} isHead={isHead} phrases={phrases.data ?? []} />)}
        {data.data?.pupils.length === 0 && <p className="text-sm text-ink/50">No pupils in this class.</p>}
      </div>
    </AppShell>
  );
}

function PupilRemark({ row, term, isHead, phrases }: { row: RemarkRow; term: string; isHead: boolean; phrases: Phrase[] }) {
  const save = useSaveRemark(term);
  const [ct, setCt] = useState(row.class_teacher_comment);
  const [ht, setHt] = useState(row.head_teacher_comment);
  const [conduct, setConduct] = useState(row.conduct);
  const [msg, setMsg] = useState("");
  useEffect(() => { setCt(row.class_teacher_comment); setHt(row.head_teacher_comment); setConduct(row.conduct); }, [row.class_teacher_comment, row.head_teacher_comment, row.conduct]);
  const suggest = (role: Phrase["role"]) => phrases.filter((x) => x.role === role && (row.average === null || (x.min_average <= row.average && row.average <= x.max_average)));
  const run = (v: Parameters<typeof save.mutate>[0]) => { setMsg(""); save.mutate(v, { onSuccess: () => setMsg("Saved ✓"), onError: (e) => setMsg(errorMessage(e)) }); };
  const locked = row.published;
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2">
        <div><span className="font-semibold text-ink">{row.name}</span> <span className="text-xs text-ink/50 font-data">{row.admission_number}</span></div>
        <div className="text-sm text-ink/60">{row.average !== null ? `Term average ${row.average}` : "No results yet"}{locked && <span className="ml-3 text-chalkboard-light font-semibold">Published</span>}</div>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="md:col-span-2">
          <label className="block text-sm text-ink/70 mb-1" htmlFor={`ct-${row.pupil}`}>Class teacher’s comment</label>
          <textarea id={`ct-${row.pupil}`} aria-label={`Class teacher's comment for ${row.name}`} rows={2} maxLength={400} disabled={locked} value={ct} onChange={(e) => setCt(e.target.value)}
            onBlur={() => ct !== row.class_teacher_comment && run({ pupil: row.pupil, class_teacher_comment: ct })} className="w-full border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm" />
          {!locked && <Chips items={suggest("class_teacher")} onPick={(t) => { setCt(t); run({ pupil: row.pupil, class_teacher_comment: t }); }} />}
        </div>
        <div>
          <label className="block text-sm text-ink/70 mb-1" htmlFor={`cd-${row.pupil}`}>Conduct</label>
          <select id={`cd-${row.pupil}`} aria-label={`Conduct for ${row.name}`} disabled={locked} value={conduct} onChange={(e) => { setConduct(e.target.value); run({ pupil: row.pupil, conduct: e.target.value }); }} className="w-full border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm">
            <option value="">Not set</option>{CONDUCT.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </div>
        {isHead && (
          <div className="md:col-span-3">
            <label className="block text-sm text-ink/70 mb-1" htmlFor={`ht-${row.pupil}`}>Head teacher’s comment</label>
            <textarea id={`ht-${row.pupil}`} aria-label={`Head teacher's comment for ${row.name}`} rows={2} maxLength={400} disabled={locked} value={ht} onChange={(e) => setHt(e.target.value)}
              onBlur={() => ht !== row.head_teacher_comment && run({ pupil: row.pupil, head_teacher_comment: ht })} className="w-full border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm" />
            {!locked && <Chips items={suggest("head_teacher")} onPick={(t) => { setHt(t); run({ pupil: row.pupil, head_teacher_comment: t }); }} />}
          </div>
        )}
      </div>
      <p className="text-xs mt-2 min-h-[1rem]" aria-live="polite">{save.isPending ? "Saving…" : <span className={msg === "Saved ✓" ? "text-chalkboard-light font-semibold" : "text-stamp"}>{msg}</span>}</p>
    </Card>
  );
}

function Chips({ items, onPick }: { items: Phrase[]; onPick: (t: string) => void }) {
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap gap-1.5 mt-1.5" aria-label="Suggested phrases">
      {items.map((x) => <button key={x.id} type="button" onClick={() => onPick(x.text)} className="text-xs border border-ink/20 rounded-full px-2.5 py-1 hover:bg-ink/5 text-left">{x.text}</button>)}
    </div>
  );
}

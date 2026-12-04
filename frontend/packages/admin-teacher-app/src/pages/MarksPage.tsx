import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import { useSubjects, useTerms } from "../lib/queries/academics";
import { useRequestRemark } from "../lib/queries/termRules";
import { useClassOptions } from "../lib/classOptions";
import {
  useAssessments,
  useAssessmentScores,
  useComputeResults,
  useCreateAssessment,
  useEnterScore,
  useTermResults,
} from "../lib/queries/assessments";
import { useRoster } from "../lib/queries/roster";
import { downloadMarksTemplate, useAssessmentHistory, useAssessmentTypes, useImportMarks, useSessions, type ImportResult } from "../lib/queries/exams";
import { errorMessage } from "../lib/queries/util";
import { useMyScope, useSetupStatus, useSubmitSheet, useUnsubmitSheet } from "../lib/queries/examFlow";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { EXAM_SETUP_ROLES, canSee } from "../lib/roles";

export function MarksPage() {
  const terms = useTerms();
  const subjects = useSubjects();
  const { options: classOptions } = useClassOptions();

  const [termId, setTermId] = useState("");
  const [classKey, setClassKey] = useState("");
  const [subjectId, setSubjectId] = useState("");
  const [assessmentId, setAssessmentId] = useState("");
  const [showNew, setShowNew] = useState(false);
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const isAdmin = role === "platform_super_admin" || canSee(role, EXAM_SETUP_ROLES);
  const status = useSetupStatus();
  // Once the school has a result scheme, the scheme alone decides how much each part counts.
  const underScheme = status.data ? !status.data.scheme.legacy_weights : false;

  // Default to the current term once terms load.
  useEffect(() => {
    if (!termId && terms.data?.length) {
      setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id);
    }
  }, [terms.data, termId]);

  // A subject teacher may pick only their own classes and subjects; a class teacher also the rest of their class.
  const myScope = useMyScope(termId);
  const restricted = myScope.data?.restricted === true;
  const scopeRows = restricted ? (myScope.data?.rows ?? []) : [];
  const allowedClasses = restricted
    ? classOptions.filter((o) => scopeRows.some((r) => (o.stream ? r.stream === o.stream : !r.stream && r.class_level === o.classLevel)))
    : classOptions;
  const cls = allowedClasses.find((o) => o.value === classKey);
  const subjectChoices = restricted
    ? scopeRows.filter((r) => cls && (cls.stream ? r.stream === cls.stream : !r.stream && r.class_level === cls.classLevel))
        .map((r) => ({ value: r.subject, label: r.basis === "on_behalf" ? `${r.subject_name} (on behalf)` : r.subject_name }))
    : (subjects.data ?? []).map((s) => ({ value: s.id, label: s.name }));
  const scope = { term: termId, subject: subjectId, stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel };
  const ready = Boolean(termId && subjectId && cls);

  const assessments = useAssessments(scope);
  const selected = assessments.data?.find((a) => a.id === assessmentId);
  // Entering for a subject someone else teaches (class teacher, Director of Studies): every change needs a reason.
  const onBehalf = (selected as { entry_basis?: string } | undefined)?.entry_basis === "on_behalf";

  // Drop the selected assessment when the class/subject/term changes under it.
  useEffect(() => setAssessmentId(""), [termId, classKey, subjectId]);

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Marks</h1>
      <p className="text-ink/60 text-sm mb-8">Create assessments, enter scores for each pupil, then compute term results.</p>

      <Card className="mb-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <SelectField
            label="Term" id="marks-term" value={termId} onChange={setTermId}
            options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))}
          />
          <SelectField
            label="Class" id="marks-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…"
            options={allowedClasses.map((o) => ({ value: o.value, label: o.label }))}
          />
          <SelectField
            label="Subject" id="marks-subject" value={subjectId} onChange={setSubjectId} placeholder="Choose a subject…"
            options={subjectChoices}
          />
        </div>
      </Card>

      {!ready ? (
        <p className="text-sm text-ink/50">Pick a term, class and subject to see its assessments.</p>
      ) : (
        <>
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-display text-xl font-medium text-ink">Assessments</h2>
            <Button variant="secondary" onClick={() => setShowNew((s) => !s)}>{showNew ? "Cancel" : "New assessment"}</Button>
          </div>

          {showNew && (
            <NewAssessmentForm
              underScheme={underScheme} isAdmin={isAdmin}
              scope={scope}
              onDone={(id) => { setShowNew(false); setAssessmentId(id); }}
            />
          )}

          <div className="flex flex-wrap gap-2 mb-6" role="tablist" aria-label="Assessments">
            {assessments.data?.map((a) => (
              <button
                key={a.id}
                role="tab"
                aria-selected={a.id === assessmentId}
                onClick={() => setAssessmentId(a.id)}
                className={`px-3 py-2 text-sm border rounded-sm transition-colors ${
                  a.id === assessmentId ? "bg-chalkboard text-manila border-chalkboard" : "border-ink/20 hover:border-ink/40 text-ink"
                }`}
              >
                {a.submitted_at ? "✓ " : ""}{a.name}
                <span className="ml-2 font-data text-xs opacity-70">/{a.max_score}{underScheme ? "" : ` · ${a.weight_percent}%`}</span>
              </button>
            ))}
            {assessments.data?.length === 0 && <p className="text-sm text-ink/50">No assessments for this class yet.</p>}
          </div>

          {selected && (
            <>
              <SheetPanel assessmentId={selected.id} submittedAt={selected.submitted_at ?? null} onBehalf={onBehalf} />
              <BulkUpload assessmentId={selected.id} name={selected.name} closed={selected.session_status === "closed" || selected.session_status === "moderated"} onBehalf={onBehalf} />
              <ScoreGrid assessmentId={selected.id} maxScore={selected.max_score} scope={scope} sessionStatus={selected.session_status ?? null} onBehalf={onBehalf} />
              <HistoryPanel assessmentId={selected.id} />
            </>
          )}

          <ResultsPanel scope={scope} />
        </>
      )}
    </AppShell>
  );
}

type Scope = { term: string; subject: string; stream?: string; classLevel?: string };

/** Hand the sheet in once every pupil has a mark (or is absent / excused). Changing a mark takes it back. */
function SheetPanel({ assessmentId, submittedAt, onBehalf }: { assessmentId: string; submittedAt: string | null; onBehalf: boolean }) {
  const submit = useSubmitSheet();
  const unsubmit = useUnsubmitSheet();
  const [why, setWhy] = useState("");
  const err = submit.error ?? unsubmit.error;
  const blocked = onBehalf && !why.trim();
  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold text-ink">{submittedAt ? "Sheet handed in" : "Hand in this sheet"}</h3>
          <p className="text-sm text-ink/60">{submittedAt ? `Submitted ${new Date(submittedAt).toLocaleString()}. Changing a mark takes it back.` : "Every pupil needs a mark, or to be marked absent or excused."}</p>
        </div>
        {submittedAt
          ? <Button type="button" variant="secondary" disabled={unsubmit.isPending || blocked} onClick={() => { submit.reset(); unsubmit.mutate({ id: assessmentId, reason: why }); }}>Take back to edit</Button>
          : <Button type="button" disabled={submit.isPending || blocked} onClick={() => { unsubmit.reset(); submit.mutate({ id: assessmentId, reason: why }); }}>{submit.isPending ? "Submitting…" : "Submit sheet"}</Button>}
      </div>
      {onBehalf && <TextField label="Reason (you are handing this in for the subject teacher)" id="sheet-reason" value={why} onChange={(e) => setWhy(e.target.value)} />}
      {err && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(err)}</p>}
    </Card>
  );
}

function NewAssessmentForm({ scope, onDone, underScheme, isAdmin }: { scope: Scope; onDone: (id: string) => void; underScheme: boolean; isAdmin: boolean }) {
  const create = useCreateAssessment();
  const types = useAssessmentTypes();
  const sessions = useSessions(scope.term);
  const [name, setName] = useState("");
  const [typeId, setTypeId] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [max, setMax] = useState("100");
  const [weight, setWeight] = useState("");
  // Under a result scheme exam papers come from the exam event, so a teacher adds continuous assessments only.
  const activeTypes = (types.data ?? []).filter((t) => t.is_active && (!underScheme || isAdmin || (t as { category?: string }).category === "continuous"));

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate(
      {
        term: scope.term, subject: scope.subject,
        stream: scope.stream ?? null, class_level: scope.stream ? null : (scope.classLevel ?? null),
        name, type_ref: typeId, session: underScheme && !isAdmin ? null : (sessionId || null), max_score: Number(max),
        ...(underScheme ? {} : { weight_percent: Number(weight) }),
      } as never,
      { onSuccess: (a) => onDone((a as { id: string }).id) },
    );
  }

  return (
    <Card className="mb-6">
      <form onSubmit={submit} className="grid grid-cols-2 md:grid-cols-3 gap-4 items-end" aria-label="New assessment">
        <TextField label="Name" id="as-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mid-term test" required />
        <SelectField label="Kind" id="as-type" value={typeId} onChange={setTypeId} placeholder="Choose…" required
          options={activeTypes.map((t) => ({ value: t.id, label: t.name }))} />
        {(!underScheme || isAdmin) && (
          <SelectField label="Exam session" id="as-session" value={sessionId} onChange={setSessionId} placeholder={underScheme ? "Continuous assessment" : "None"}
            options={(sessions.data ?? []).map((x) => ({ value: x.id, label: `${x.name} (${x.status.replace("_", " ")})` }))} />
        )}
        <TextField label="Out of" id="as-max" type="number" min={1} value={max} onChange={(e) => setMax(e.target.value)} required />
        {!underScheme && <TextField label="Weight %" id="as-weight" type="number" min={0} max={100} value={weight} onChange={(e) => setWeight(e.target.value)} required />}
        {underScheme && <p className="col-span-2 text-sm text-ink/60">How much this counts is decided by the school's result scheme. You only set the maximum mark.</p>}
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create assessment"}</Button>
          {activeTypes.length > 0 && sessions.isSuccess && (sessions.data?.length ?? 0) === 0 && <span className="text-sm text-ink/60">No exam session for this term yet — leave it as None, or ask the head teacher to create one under Exam setup.</span>}
          {activeTypes.length === 0 && <span className="text-sm text-ink/60">No assessment kinds yet: the head teacher adds them under Exam setup.</span>}
          {create.error && <span role="alert" className="text-sm text-stamp">{errorMessage(create.error)}</span>}
        </div>
      </form>
    </Card>
  );
}

function BulkUpload({ assessmentId, name, closed, onBehalf }: { assessmentId: string; name: string; closed: boolean; onBehalf: boolean }) {
  const imp = useImportMarks(assessmentId);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const run = (confirm: boolean) => {
    if (!file) return;
    setErr("");
    imp.mutate({ file, confirm, reason }, { onSuccess: setResult, onError: (e) => { setResult(null); setErr(errorMessage(e)); } });
  };
  const s = result?.summary;
  return (
    <Card className="mb-6">
      <h3 className="font-semibold text-ink mb-1">Upload marks from Excel or CSV</h3>
      <p className="text-sm text-ink/60 mb-3">Download the class sheet, fill in the Mark column (AB = absent, EX = excused), then upload it. You see every row checked before anything is saved.</p>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="secondary" onClick={() => downloadMarksTemplate(assessmentId, name).catch((e) => setErr(errorMessage(e)))}>Download class sheet</Button>
        <label className="text-sm">
          <span className="sr-only">Marks file</span>
          <input type="file" aria-label="Marks file" accept=".xlsx,.csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); setErr(""); }} />
        </label>
        {(closed || onBehalf) && <TextField label={onBehalf ? "Reason (on behalf of the subject teacher)" : "Reason for changes"} id="bulk-reason" value={reason} onChange={(e) => setReason(e.target.value)} />}
        <Button type="button" disabled={!file || imp.isPending} onClick={() => run(false)}>{imp.isPending ? "Checking…" : "Check file"}</Button>
      </div>
      {err && <p role="alert" className="text-sm text-stamp mt-3">{err}</p>}
      {result && s && (
        <div className="mt-4">
          <p role="status" className="text-sm text-ink mb-2">
            {result.applied
              ? `Saved: ${s.new} new, ${s.change} changed, ${s.unchanged} unchanged.`
              : s.error > 0
                ? `${s.error} row${s.error === 1 ? " has" : "s have"} a problem. Nothing is saved until the file is clean.`
                : `Ready to save: ${s.new} new, ${s.change} changed, ${s.unchanged} unchanged, ${s.skip} left blank.`}
          </p>
          {!result.applied && (
            <div className="max-h-64 overflow-auto border border-ink/10 rounded-sm">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs uppercase text-ink/50"><th className="px-3 py-2">Row</th><th>Adm. no.</th><th>Pupil</th><th>Class</th><th>Stream</th><th>Mark</th><th>Result</th></tr></thead>
                <tbody>
                  {result.rows.filter((r) => r.action !== "unchanged").map((r) => (
                    <tr key={r.row} className={`border-t border-ink/5 ${r.action === "error" ? "bg-stamp/5" : ""}`}>
                      <td className="px-3 py-1.5 font-data">{r.row}</td><td className="font-data">{r.admission_number}</td><td>{r.pupil_name}</td><td>{r.class_name || "—"}</td><td>{r.stream_name || "—"}</td><td className="font-data">{r.mark}</td>
                      <td className={r.action === "error" ? "text-stamp" : "text-ink/70"}>{r.action === "error" ? r.error : r.action === "new" ? "New" : r.action === "change" ? "Changed" : "Left blank"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!result.applied && s.error === 0 && (s.new + s.change) > 0 && (
            <Button type="button" className="mt-3" disabled={imp.isPending} onClick={() => run(true)}>Save {s.new + s.change} marks</Button>
          )}
        </div>
      )}
    </Card>
  );
}

function HistoryPanel({ assessmentId }: { assessmentId: string }) {
  const [open, setOpen] = useState(false);
  const h = useAssessmentHistory(open ? assessmentId : null);
  const show = (score: string | null, st: string) => (st === "present" ? (score !== null ? String(Number(score)) : "—") : st === "absent" ? "AB" : st === "excused" ? "EX" : "—");
  return (
    <div className="mb-6">
      <button type="button" className="text-sm underline text-ink/70" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} change history</button>
      {open && (
        <Card className="mt-2 p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase text-ink/50"><th className="px-4 py-2">When</th><th>Pupil</th><th>From</th><th>To</th><th>By</th><th>Reason</th></tr></thead>
            <tbody>
              {h.data?.map((r) => (
                <tr key={r.id} className="border-t border-ink/5">
                  <td className="px-4 py-1.5 font-data text-xs">{new Date(r.changed_at).toLocaleString()}</td><td>{r.pupil_name}</td>
                  <td className="font-data">{r.old_status ? show(r.old_score, r.old_status) : "—"}</td><td className="font-data">{show(r.new_score, r.new_status)}</td><td>{r.changed_by_name}</td><td className="text-ink/70">{r.reason}</td>
                </tr>
              ))}
              {h.data?.length === 0 && <tr><td colSpan={6} className="px-4 py-4 text-center text-ink/40">No marks entered yet.</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}

function ScoreGrid({ assessmentId, maxScore, scope, sessionStatus, onBehalf }: { assessmentId: string; maxScore: number; scope: Scope; sessionStatus: string | null; onBehalf: boolean }) {
  const roster = useRoster({ stream: scope.stream, classLevel: scope.classLevel });
  const [behalfReason, setBehalfReason] = useState("");
  const scores = useAssessmentScores(assessmentId);
  const saved = useMemo(() => new Map((scores.data ?? []).map((s) => [s.pupil, { score: s.score == null ? "" : String(Number(s.score)), status: s.status ?? "present" }])), [scores.data]);
  const closed = sessionStatus === "closed" || sessionStatus === "moderated";
  const termsQ = useTerms();
  const termClosed = (termsQ.data?.find((t) => t.id === scope.term) as any)?.status === "closed";

  return (
    <Card className="p-0 overflow-hidden mb-8">
      {onBehalf && (
        <div role="note" className="px-6 py-3 bg-marigold/15 border-b border-ink/10 text-sm" data-testid="on-behalf-note">
          <p className="mb-2">You are entering marks <strong>on behalf of the subject teacher</strong>. Say why once; it is kept with every mark you save here.</p>
          <TextField label="Reason" id="behalf-reason" value={behalfReason} onChange={(e) => setBehalfReason(e.target.value)} placeholder="For example: teacher on sick leave" />
        </div>
      )}
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
            <th className="px-6 py-3 font-semibold">Pupil</th>
            <th className="px-6 py-3 font-semibold">Adm. No.</th>
            <th className="px-6 py-3 font-semibold w-56">Score (out of {maxScore})</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-ink/5">
          {roster.data?.map((p) => (
            <ScoreRow
              key={`${assessmentId}-${p.id}`}
              assessmentId={assessmentId} pupilId={p.id} maxScore={maxScore}
              name={`${p.first_name} ${p.last_name}`} admissionNumber={p.admission_number}
              saved={saved.get(p.id)} loaded={!scores.isLoading} needsReason={closed} termClosed={termClosed} notOpen={sessionStatus === "draft"}
              behalfReason={onBehalf ? behalfReason : ""} onBehalf={onBehalf}
            />
          ))}
          {roster.data?.length === 0 && (
            <tr><td colSpan={3} className="px-6 py-6 text-center text-ink/40">No active pupils enrolled in this class.</td></tr>
          )}
        </tbody>
      </table>
    </Card>
  );
}

type Mode = "present" | "absent" | "excused";

function ScoreRow(props: {
  assessmentId: string; pupilId: string; name: string; admissionNumber: string;
  maxScore: number; saved?: { score: string; status: string }; loaded: boolean; needsReason: boolean; notOpen: boolean; termClosed?: boolean;
  behalfReason?: string; onBehalf?: boolean;
}) {
  const enter = useEnterScore(props.assessmentId);
  const remark = useRequestRemark();
  const [asking, setAsking] = useState(false);
  const [newScore, setNewScore] = useState("");
  const [why, setWhy] = useState("");
  const [value, setValue] = useState("");
  const [mode, setMode] = useState<Mode>("present");
  const [reason, setReason] = useState("");
  const [dirty, setDirty] = useState(false);

  // Adopt the server value until the user starts typing.
  useEffect(() => {
    if (!dirty) { setValue(props.saved?.score ?? ""); setMode((props.saved?.status as Mode) ?? "present"); }
  }, [props.saved, dirty]);

  function save(nextMode: Mode, nextValue: string) {
    if (nextMode === "present" && nextValue.trim() === "") return;
    if (props.needsReason && !reason.trim()) return;
    // On behalf of the subject teacher, one shared reason covers the whole sheet; a closed-session reason still wins.
    const why = reason.trim() || props.behalfReason?.trim() || "";
    if (props.onBehalf && !why) return;
    enter.mutate(
      { pupil: props.pupilId, score: nextMode === "present" ? nextValue : null, status: nextMode, reason: why },
      { onSuccess: () => { setDirty(false); setReason(""); } },
    );
  }
  const commit = () => { if (dirty) save(mode, value); };
  const outOfRange = mode === "present" && value !== "" && (Number(value) > props.maxScore || Number(value) < 0);
  const waitingForReason = (props.needsReason && dirty && !reason.trim()) || (!!props.onBehalf && dirty && !reason.trim() && !props.behalfReason?.trim());

  if (props.termClosed) {
    return (
      <tr>
        <td className="px-6 py-3">{props.name}</td>
        <td className="px-6 py-3 font-data text-ink/60">{props.admissionNumber}</td>
        <td className="px-6 py-2 text-sm">
          <span className="font-data">{props.saved?.status === "present" || !props.saved ? (props.saved?.score ?? "—") : props.saved.status}</span>
          <span className="ml-3 text-xs text-ink/50">Term closed</span>
          {!asking ? (
            <button type="button" className="ml-3 text-xs underline" onClick={() => setAsking(true)}>Request re-mark</button>
          ) : (
            <span className="flex flex-wrap items-center gap-2 mt-2">
              <input aria-label={`Corrected mark for ${props.name}`} type="number" step="0.01" min={0} max={props.maxScore} value={newScore} onChange={(e) => setNewScore(e.target.value)} className="w-20 border border-ink/20 rounded-sm px-2 py-1 text-sm" />
              <input aria-label={`Reason for re-mark of ${props.name}`} placeholder="Reason" value={why} onChange={(e) => setWhy(e.target.value)} className="w-44 border border-ink/20 rounded-sm px-2 py-1 text-sm" />
              <button type="button" className="text-xs underline" onClick={() => remark.mutate({ assessment: props.assessmentId, pupil: props.pupilId, new_score: newScore, reason: why }, { onSuccess: () => setAsking(false) })}>Send request</button>
              {remark.error && <span role="alert" className="text-stamp text-xs">{errorMessage(remark.error)}</span>}
            </span>
          )}
          {remark.isSuccess && !asking && <span className="ml-3 text-xs text-chalkboard-light">Request sent</span>}
        </td>
      </tr>
    );
  }

  return (
    <tr>
      <td className="px-6 py-3">{props.name}</td>
      <td className="px-6 py-3 font-data text-ink/60">{props.admissionNumber}</td>
      <td className="px-6 py-2">
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label={`Status for ${props.name}`} value={mode} disabled={!props.loaded || props.notOpen}
            onChange={(e) => { const m = e.target.value as Mode; setMode(m); setDirty(true); if (m !== "present") save(m, ""); }}
            className="border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm"
          >
            <option value="present">Mark</option><option value="absent">Absent</option><option value="excused">Excused</option>
          </select>
          {mode === "present" && (
            <input
              aria-label={`Score for ${props.name}`}
              type="number" step="0.01" min={0} max={props.maxScore}
              value={value} disabled={!props.loaded || props.notOpen}
              onChange={(e) => { setValue(e.target.value); setDirty(true); }}
              onBlur={commit}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
              className={`w-24 border bg-white rounded-sm px-2 py-1.5 font-data text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold ${outOfRange ? "border-stamp" : "border-ink/20"}`}
            />
          )}
          {props.needsReason && (
            <input aria-label={`Reason for changing ${props.name}`} placeholder="Reason for change" value={reason} onChange={(e) => setReason(e.target.value)} onBlur={commit}
              className="w-44 border border-ink/20 bg-white rounded-sm px-2 py-1.5 text-sm" />
          )}
          <span className="text-xs min-w-[6rem]" aria-live="polite">
            {enter.isPending && <span className="text-ink/50">Saving…</span>}
            {!enter.isPending && enter.error && <span role="alert" className="text-stamp">{errorMessage(enter.error)}</span>}
            {!enter.isPending && !enter.error && !dirty && props.saved && <span className="text-chalkboard-light font-semibold">Saved ✓</span>}
            {outOfRange && !enter.error && <span className="text-stamp">Max is {props.maxScore}</span>}
            {waitingForReason && <span className="text-stamp">Give a reason</span>}
            {props.notOpen && <span className="text-ink/50">Marks not open yet</span>}
          </span>
        </div>
      </td>
    </tr>
  );
}

function ResultsPanel({ scope }: { scope: Scope }) {
  const results = useTermResults({ term: scope.term, subject: scope.subject });
  const compute = useComputeResults();
  const roster = useRoster({ stream: scope.stream, classLevel: scope.classLevel });
  const nameById = new Map((roster.data ?? []).map((p) => [p.id, `${p.first_name} ${p.last_name}`]));
  // Results are per term+subject across the whole school; show only this class's pupils.
  const rows = (results.data ?? []).filter((r) => nameById.has(r.pupil)).sort((a, b) => (a.class_position ?? 999) - (b.class_position ?? 999));

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display text-xl font-medium text-ink">Term results</h2>
        <Button onClick={() => compute.mutate(scope)} disabled={compute.isPending}>
          {compute.isPending ? "Computing…" : "Compute results"}
        </Button>
      </div>
      {compute.error && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(compute.error)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-6 py-3 font-semibold">Pos.</th>
              <th className="px-6 py-3 font-semibold">Pupil</th>
              <th className="px-6 py-3 font-semibold">Continuous</th>
              <th className="px-6 py-3 font-semibold">Exam</th>
              <th className="px-6 py-3 font-semibold">Final</th>
              <th className="px-6 py-3 font-semibold">Grade</th>
              <th className="px-6 py-3 font-semibold">Locked</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="px-6 py-3 font-data">{r.class_position ?? "—"}</td>
                <td className="px-6 py-3">{nameById.get(r.pupil)}</td>
                <td className="px-6 py-3 font-data">{r.continuous_score ?? "—"}</td>
                <td className="px-6 py-3 font-data">{r.exam_score ?? "—"}</td>
                <td className="px-6 py-3 font-data font-semibold">{r.final_score ?? "—"}</td>
                <td className="px-6 py-3"><span className="stamp-grade font-data font-semibold text-stamp">{r.grade_label || "—"}</span></td>
                <td className="px-6 py-3 text-ink/50">{r.is_locked ? "Yes" : "No"}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr><td colSpan={7} className="px-6 py-6 text-center text-ink/40">No results computed yet — enter scores, then press “Compute results”.</td></tr>
            )}
          </tbody>
        </table>
      </Card>
    </section>
  );
}

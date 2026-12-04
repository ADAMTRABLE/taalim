import { useMemo, useState } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField } from "../../components/ui/Field";
import { useAcademicYears, useTerms } from "../../lib/queries/academics";
import { errorsOf, rawOf, summaryOf, useCommitImport, useImportBatch, type ImportRow } from "../../lib/queries/imports";
import { describeError, ENTITIES } from "../../lib/importText";
import { downloadCsv, toCsv } from "../../lib/csv";
import { formatUGX } from "../../lib/money";
import { errorMessage } from "../../lib/queries/util";

const SHOW_STEP = 100;

function cells(entity: string, raw: Record<string, string>): string[] {
  if (entity === "pupils") return [raw.admission_number, `${raw.first_name ?? ""} ${raw.last_name ?? ""}`.trim(), raw.class_level, raw.stream];
  if (entity === "guardians") return [`${raw.first_name ?? ""} ${raw.last_name ?? ""}`.trim(), raw.phone, raw.linked_pupil_admission_number];
  return [raw.pupil_admission_number, formatNumber(raw.opening_balance_minor_units), ""];
}
const formatNumber = (v?: string) => {
  const n = Number((v ?? "").replace(/,/g, ""));
  return Number.isFinite(n) && v ? formatUGX(n) : v ?? "";
};
const HEADS: Record<string, string[]> = {
  pupils: ["Admission no.", "Name", "Class", "Stream"],
  guardians: ["Name", "Phone", "Pupil admission no."],
  opening_balances: ["Pupil admission no.", "Amount", ""],
};

export function ReviewBatch({ batchId, canCommit, onClose }: { batchId: string; canCommit: boolean; onClose: () => void }) {
  const q = useImportBatch(batchId);
  const years = useAcademicYears();
  const terms = useTerms();
  const commit = useCommitImport();
  const [yearId, setYearId] = useState("");
  const [termId, setTermId] = useState("");
  const [onlyProblems, setOnlyProblems] = useState(true);
  const [shown, setShown] = useState(SHOW_STEP);
  const [confirming, setConfirming] = useState(false);

  const batch = q.data;
  const info = ENTITIES.find((e) => e.key === batch?.entity_type);
  const rows = batch?.rows ?? [];
  const s = batch ? summaryOf(batch) : {};
  const flagged = rows.filter((r) => r.status === "flagged");
  const ready = rows.filter((r) => r.status === "valid").length;

  const visible = useMemo(() => (onlyProblems && flagged.length > 0 ? flagged : rows), [onlyProblems, flagged, rows]);

  if (q.isLoading) return <p className="text-sm text-ink/50">Loading…</p>;
  if (q.isError || !batch || !info) return <p role="alert" className="text-sm text-stamp">{errorMessage(q.error)} <button className="underline" onClick={onClose}>Back</button></p>;

  const done = batch.status === "committed";
  const checkedYear = s.academic_year ?? "";            // the year the streams were validated against at upload
  const enrolYear = yearId || checkedYear;
  const needsChoice = info.needs === "academic_year" ? !enrolYear : info.needs === "term" ? !termId : false;

  function downloadProblems() {
    const header = ["row", ...Object.keys(rawOf(flagged[0] ?? rows[0])), "what_to_fix"];
    const body = flagged.map((r) => [r.row_number, ...Object.values(rawOf(r)), errorsOf(r).map(describeError).join("; ")]);
    downloadCsv(`${batch!.original_filename.replace(/\.csv$/i, "") || "import"}_problems.csv`, toCsv(header, body));
  }

  return (
    <div>
      <button className="text-sm underline underline-offset-2 mb-4" onClick={onClose}>← Back to imports</button>
      <h2 className="font-display text-2xl font-medium text-ink mb-1">{info.title} · {batch.original_filename || "file"}</h2>

      <div className="grid grid-cols-3 gap-3 my-5 max-w-xl" aria-label="Summary">
        <Tile label="Rows in file" value={s.total_rows ?? rows.length} />
        <Tile label={done ? "Imported" : "Ready to import"} value={done ? s.committed_count ?? 0 : ready} tone="good" />
        <Tile label="Problems (skipped)" value={s.flagged_count ?? flagged.length} tone={flagged.length ? "bad" : undefined} />
      </div>

      {done && (
        <p role="status" className="rounded-sm border border-chalkboard/30 bg-chalkboard/10 px-4 py-3 text-sm mb-5 max-w-xl">
          <b>Done.</b> {s.committed_count ?? 0} row{s.committed_count === 1 ? " was" : "s were"} imported.{s.skipped_at_commit ? ` ${s.skipped_at_commit} row${s.skipped_at_commit === 1 ? " was" : "s were"} left out because the stream does not fit the year you chose; see the problems below.` : ""}
          {flagged.length > 0 && <> {flagged.length} row{flagged.length === 1 ? " had" : "s had"} problems and {flagged.length === 1 ? "was" : "were"} <b>not</b> imported — fix them in the file and upload just those rows.</>}
        </p>
      )}

      {!done && flagged.length > 0 && (
        <p className="text-sm text-ink mb-4 max-w-2xl">
          <b>{flagged.length} row{flagged.length === 1 ? " has a problem" : "s have problems"}.</b> Problem rows are never imported and never guessed at.
          You can import the {ready} good row{ready === 1 ? "" : "s"} now and fix the rest later, or fix the file and check it again.
        </p>
      )}

      {flagged.length > 0 && (
        <div className="flex flex-wrap items-center gap-4 mb-3">
          <label className="text-sm flex items-center gap-2">
            <input type="checkbox" checked={onlyProblems} onChange={(e) => { setOnlyProblems(e.target.checked); setShown(SHOW_STEP); }} /> Show only rows with problems
          </label>
          <Button variant="secondary" onClick={downloadProblems}>Download problem rows to fix</Button>
        </div>
      )}

      <Card className="p-0 overflow-x-auto mb-6">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-4 py-2 w-16">Row</th>{HEADS[info.key].map((h, i) => <th key={i} className="px-4 py-2">{h}</th>)}<th className="px-4 py-2">Result</th>
            </tr>
          </thead>
          <tbody>
            {visible.slice(0, shown).map((r) => <Row key={r.id} row={r} entity={info.key} />)}
          </tbody>
        </table>
        {visible.length > shown && (
          <div className="p-3 text-center"><Button variant="secondary" onClick={() => setShown(shown + SHOW_STEP)}>Show more ({visible.length - shown} left)</Button></div>
        )}
      </Card>

      {!done && (
        <Card className="max-w-xl">
          <h3 className="font-display text-lg font-medium text-ink mb-3">Import the {ready} good row{ready === 1 ? "" : "s"}</h3>
          {!canCommit ? (
            <p className="text-sm text-ink/70">Your role cannot approve imports. Ask the School Admin or Head Teacher to open this file under “Past imports” and approve it.</p>
          ) : ready === 0 ? (
            <p className="text-sm text-ink/70">There is nothing valid to import. Fix the problems in your file and check it again.</p>
          ) : (
            <div className="space-y-4">
              {info.needs === "academic_year" && (
                <div>
                  <SelectField label="Enrol these pupils in academic year" id="imp-year" value={enrolYear} onChange={setYearId} required placeholder="Choose…"
                    options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name + (y.is_current ? " (current)" : "") }))} />
                  {checkedYear && enrolYear !== checkedYear && (
                    <p className="text-xs text-ink/60 mt-1">The streams in this file were checked against {s.academic_year_name}. Streams are checked again for the year you choose, and a row that does not fit is left out, not placed by guesswork.</p>
                  )}
                </div>
              )}
              {info.needs === "term" && (
                <SelectField label="Add the opening balance to term" id="imp-term" value={termId} onChange={setTermId} required placeholder="Choose…"
                  options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
              )}
              {commit.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(commit.error)}</p>}
              {!confirming ? (
                <Button disabled={needsChoice} onClick={() => setConfirming(true)}>Import {ready} row{ready === 1 ? "" : "s"}…</Button>
              ) : (
                <div className="rounded-sm border border-marigold/50 bg-marigold/10 p-3 text-sm">
                  <p className="mb-3">This will save <b>{ready}</b> {info.title.toLowerCase()} record{ready === 1 ? "" : "s"}{flagged.length ? ` and skip ${flagged.length} problem row${flagged.length === 1 ? "" : "s"}` : ""}. It cannot be undone from this screen.</p>
                  <div className="flex gap-3">
                    <Button disabled={commit.isPending} onClick={() => commit.mutate({ id: batch.id, academic_year: enrolYear || undefined, term: termId || undefined }, { onSettled: () => setConfirming(false) })}>
                      {commit.isPending ? "Importing…" : "Yes, import now"}
                    </Button>
                    <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

function Tile({ label, value, tone }: { label: string; value: number; tone?: "good" | "bad" }) {
  return (
    <div className="bg-white/70 border border-ink/10 rounded-sm px-4 py-3">
      <div className={`font-display text-3xl ${tone === "bad" ? "text-stamp" : tone === "good" ? "text-chalkboard" : "text-ink"}`}>{value.toLocaleString()}</div>
      <div className="text-xs text-ink/60">{label}</div>
    </div>
  );
}

function Row({ row, entity }: { row: ImportRow; entity: string }) {
  const errs = errorsOf(row);
  const c = cells(entity, rawOf(row));
  return (
    <tr className="border-b border-ink/5 align-top">
      <td className="px-4 py-2 font-data text-xs text-ink/50">{row.row_number}</td>
      {c.map((v, i) => <td key={i} className="px-4 py-2">{v || <span className="text-ink/30">—</span>}</td>)}
      <td className="px-4 py-2">
        {row.status === "committed" ? <span className="text-chalkboard font-semibold">Imported</span>
          : errs.length === 0 ? <span className="text-chalkboard">Ready</span>
          : <ul className="text-stamp text-xs space-y-0.5">{errs.map((e, i) => <li key={i}>{describeError(e)}</li>)}</ul>}
      </td>
    </tr>
  );
}

import { useRef, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { StatusBadge } from "../components/ui/Badge";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { IMPORT_COMMIT_ROLES, IMPORT_UPLOAD_ROLES, canSee } from "../lib/roles";
import { ENTITIES, sniffCsv, type EntityInfo } from "../lib/importText";
import { downloadTemplate, summaryOf, useImportBatches, useUploadImport, type EntityType } from "../lib/queries/imports";
import { errorMessage } from "../lib/queries/util";
import { useAcademicYears } from "../lib/queries/academics";
import { SelectField } from "../components/ui/Field";
import { ReviewBatch } from "./imports/ReviewBatch";

export function ImportPage() {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const canUpload = canSee(role, IMPORT_UPLOAD_ROLES);
  const canCommit = canSee(role, IMPORT_COMMIT_ROLES);
  const [batchId, setBatchId] = useState<string | null>(null);

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Import data</h1>
      <p className="text-ink/60 text-sm mb-6 max-w-2xl">
        Bring in pupils, guardians and opening balances from a spreadsheet. Nothing is saved until you have seen what will happen and confirmed it.
      </p>
      {batchId ? (
        <ReviewBatch batchId={batchId} canCommit={canCommit} onClose={() => setBatchId(null)} />
      ) : (
        <>
          {!canUpload && (
            <p role="status" className="mb-6 rounded-sm border border-marigold/50 bg-marigold/10 px-4 py-3 text-sm">
              Your role can review and approve uploaded files but not upload them. Open one from “Past imports” below.
            </p>
          )}
          {canUpload && <Start onUploaded={setBatchId} />}
          <PastImports onOpen={setBatchId} canCommit={canCommit} />
        </>
      )}
    </AppShell>
  );
}

function Start({ onUploaded }: { onUploaded: (id: string) => void }) {
  const [entity, setEntity] = useState<EntityInfo>(ENTITIES[0]);
  const [file, setFile] = useState<{ name: string; text: string; rows: number; warning: string | null } | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const upload = useUploadImport();
  const input = useRef<HTMLInputElement>(null);
  // Streams belong to an academic year, so pupil rows are checked against the year you will enrol them in.
  const years = useAcademicYears();
  const [yearChoice, setYearChoice] = useState("");
  const yearId = yearChoice || (years.data?.find((y) => y.is_current) ?? years.data?.[0])?.id || "";

  async function pick(f: File | undefined) {
    setReadError(null);
    setFile(null);
    upload.reset();
    if (!f) return;
    if (f.size > 2_000_000) return setReadError("This file is over 2 MB. Split it into smaller files and upload them one at a time.");
    if (/\.xlsx?$/i.test(f.name)) return setReadError("This is an Excel workbook. In Excel choose File → Save As → “CSV UTF-8 (Comma delimited)”, then pick that file.");
    const text = await f.text();
    const sniff = sniffCsv(text);
    if (sniff.rows === 0) return setReadError("The file has no data rows under the header line.");
    setFile({ name: f.name, text, rows: sniff.rows, warning: sniff.warning });
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr] mb-10">
      <fieldset>
        <legend className="text-xs font-semibold uppercase tracking-wide text-ink/60 mb-2">1 · What are you importing?</legend>
        <div className="space-y-2">
          {ENTITIES.map((e) => (
            <label key={e.key} className={`block cursor-pointer rounded-sm border px-4 py-3 ${entity.key === e.key ? "border-marigold bg-white" : "border-ink/15 bg-white/50 hover:border-ink/30"}`}>
              <input type="radio" name="entity" className="sr-only" checked={entity.key === e.key} onChange={() => { setEntity(e); setFile(null); upload.reset(); }} />
              <span className="font-semibold text-ink">{e.title}</span>
              <span className="block text-xs text-ink/60 mt-0.5">{e.blurb}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <Card>
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink/60 mb-3">2 · Prepare and choose your file</h2>
        <p className="text-sm text-ink mb-1"><b>{entity.order}</b></p>
        <p className="text-sm text-ink/70 mb-3">
          Columns: {entity.columns.map((c, i) => <code key={c} className="font-data text-xs bg-ink/5 px-1 py-0.5 mr-1">{c}{i < requiredCount(entity.key) ? "*" : ""}</code>)}
          <span className="block text-xs text-ink/50 mt-1">* required. The first row of the file must be these column names.</span>
          {entity.key === "pupils" && <span className="block text-xs text-ink/50 mt-1">Stream: write the stream name (East, or P1 East). It is needed when the class is split into streams, and left empty when it is not.</span>}
        </p>
        {entity.key === "pupils" && (
          <div className="max-w-xs mb-3">
            <SelectField label="Check streams for academic year" id="imp-check-year" value={yearId} onChange={setYearChoice} placeholder="Choose…"
              options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name + (y.is_current ? " (current)" : "") }))} />
          </div>
        )}
        <TemplateButton entity={entity.key} />

        <div className="mt-5">
          <label htmlFor="import-file" className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">CSV file</label>
          <input ref={input} id="import-file" type="file" accept=".csv,text/csv" onChange={(e) => void pick(e.target.files?.[0])}
            className="block w-full text-sm file:mr-3 file:rounded-sm file:border file:border-ink/20 file:bg-white file:px-3 file:py-2 file:text-sm file:font-semibold" />
        </div>
        {readError && <p role="alert" className="text-sm text-stamp mt-3">{readError}</p>}
        {file?.warning && <p role="alert" className="text-sm text-marigold-dark mt-3">{file.warning}</p>}
        {file && <p className="text-sm text-ink mt-3"><b>{file.name}</b> — {file.rows.toLocaleString()} row{file.rows === 1 ? "" : "s"} found.</p>}
        {upload.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(upload.error)}</p>}
        <div className="mt-4">
          <Button disabled={!file || upload.isPending}
            onClick={() => file && upload.mutate({ entity_type: entity.key as EntityType, csv_content: file.text, original_filename: file.name, ...(entity.key === "pupils" && yearId ? { academic_year: yearId } : {}) }, { onSuccess: (b) => onUploaded(b.id) })}>
            {upload.isPending ? "Checking…" : "Check file (nothing is saved yet)"}
          </Button>
        </div>
      </Card>
    </div>
  );
}

const requiredCount = (k: string) => (k === "pupils" ? 4 : k === "guardians" ? 3 : 2);

function TemplateButton({ entity }: { entity: EntityType }) {
  const [err, setErr] = useState<string | null>(null);
  return (
    <>
      <Button variant="secondary" onClick={() => downloadTemplate(entity).then(() => setErr(null), (e: Error) => setErr(e.message))}>Download blank template</Button>
      {err && <span role="alert" className="text-sm text-stamp ml-3">{err}</span>}
    </>
  );
}

function PastImports({ onOpen, canCommit }: { onOpen: (id: string) => void; canCommit: boolean }) {
  const list = useImportBatches();
  return (
    <section>
      <h2 className="font-display text-xl font-medium text-ink mb-3">Past imports</h2>
      {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
      {list.data?.length === 0 && <p className="text-sm text-ink/40">No imports yet.</p>}
      <ul className="space-y-2">
        {list.data?.map((b) => {
          const s = summaryOf(b);
          const waiting = b.status === "validated";
          return (
            <li key={b.id}>
              <Card className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="text-sm">
                  <span className="font-semibold text-ink">{ENTITIES.find((e) => e.key === b.entity_type)?.title}</span>
                  <span className="text-ink/50"> · {b.original_filename || "file"} · {s.total_rows ?? 0} rows</span>
                  <span className="block text-xs text-ink/50">
                    {b.status === "committed" ? `${s.committed_count ?? 0} imported, ${s.flagged_count ?? 0} skipped` : `${s.valid_count ?? 0} ready, ${s.flagged_count ?? 0} with problems`}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <StatusBadge status={b.status === "validated" ? "pending" : b.status === "committed" ? "confirmed" : "draft"} />
                  <Button variant="secondary" onClick={() => onOpen(b.id)}>{waiting ? (canCommit ? "Review & import" : "View") : "View"}</Button>
                </div>
              </Card>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

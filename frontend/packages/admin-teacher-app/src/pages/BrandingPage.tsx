import { useEffect, useRef, useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField } from "../components/ui/Field";
import { downloadSample, useBranding, useBrandingImage, useRemoveImage, useUpdateBranding, useUploadImage, type ImageKind } from "../lib/queries/branding";
import { errorMessage } from "../lib/queries/util";

function ImageCard({ kind, title, help, present, version }: { kind: ImageKind; title: string; help: string; present: boolean; version: string | null | undefined }) {
  const upload = useUploadImage(kind);
  const remove = useRemoveImage(kind);
  const image = useBrandingImage(kind, present, version);
  const input = useRef<HTMLInputElement>(null);
  const [tooBig, setTooBig] = useState("");
  function pick(file: File | undefined) {
    setTooBig(""); upload.reset();
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) { setTooBig("That picture is larger than 2 MB. Please choose a smaller one."); return; }
    upload.mutate(file);
    if (input.current) input.current.value = "";
  }
  const err = tooBig || (upload.isError ? errorMessage(upload.error) : remove.isError ? errorMessage(remove.error) : "");
  return (
    <Card>
      <h2 className="font-semibold text-ink">{title}</h2>
      <p className="text-sm text-ink/70 mb-3">{help}</p>
      <div className="min-h-[5rem] rounded border border-dashed border-ink/20 bg-paper/50 flex items-center justify-center p-3 mb-3">
        {present && image.data ? <img src={image.data} alt={`Current ${title.toLowerCase()}`} className="max-h-28 max-w-full object-contain" /> : <span className="text-sm text-ink/40">{present ? "Loading…" : "None uploaded"}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <input ref={input} id={`${kind}-file`} type="file" accept="image/png,image/jpeg" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
        <Button type="button" onClick={() => input.current?.click()} disabled={upload.isPending}>{upload.isPending ? "Uploading…" : present ? `Replace ${title.toLowerCase()}` : `Upload ${title.toLowerCase()}`}</Button>
        {present && <button type="button" className="text-sm text-stamp underline" disabled={remove.isPending} onClick={() => { if (window.confirm(`Remove the ${title.toLowerCase()}?`)) remove.mutate(); }}>Remove</button>}
        <span className="text-xs text-ink/50">PNG or JPEG, up to 2 MB</span>
      </div>
      {err && <p role="alert" className="text-sm text-stamp mt-3">{err}</p>}
    </Card>
  );
}

export function BrandingPage() {
  const branding = useBranding();
  const update = useUpdateBranding();
  const [form, setForm] = useState({ accent_color: "#1f3d2f", receipt_footer_note: "", report_footer_note: "", receipt_signature_label: "", report_left_label: "", report_right_label: "" });
  const [saved, setSaved] = useState(false);
  const [sampleBusy, setSampleBusy] = useState<string | null>(null);
  const [sampleError, setSampleError] = useState("");
  useEffect(() => { if (branding.data) { const { accent_color, receipt_footer_note, report_footer_note, receipt_signature_label, report_left_label, report_right_label } = branding.data; setForm({ accent_color, receipt_footer_note, report_footer_note, receipt_signature_label, report_left_label, report_right_label }); } }, [branding.data]);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => { setSaved(false); setForm((f) => ({ ...f, [k]: e.target.value })); };
  const hexOk = /^#[0-9a-fA-F]{6}$/.test(form.accent_color);

  function save(e: FormEvent) {
    e.preventDefault(); setSaved(false); update.reset();
    update.mutate(form, { onSuccess: () => setSaved(true) });
  }
  async function sample(doc: "receipt" | "report-card") {
    setSampleBusy(doc); setSampleError("");
    try { await downloadSample(doc); } catch (e) { setSampleError(errorMessage(e)); } finally { setSampleBusy(null); }
  }
  const d = branding.data;
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Receipts and report cards</h1>
      <p className="text-ink/60 text-sm mb-6">Make the school’s printed documents look like its own. Changes apply to every receipt and report card from now on, including ones already issued when they are printed again.</p>
      {branding.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
      {branding.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(branding.error)}</p>}
      {d && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 max-w-5xl">
          <ImageCard kind="logo" title="Logo" help="Shown beside the school name and contact lines." present={d.has_logo} version={d.updated_at} />
          <ImageCard kind="letterhead" title="Letterhead" help="A full-width banner with your name and details already on it. It replaces the printed name and contact lines, so use one or the other." present={d.has_letterhead} version={d.updated_at} />
          <Card className="lg:col-span-2">
            <form onSubmit={save} className="grid grid-cols-1 md:grid-cols-2 gap-4" aria-label="Document wording and colour">
              <div>
                <TextField label="Accent colour" id="b-accent" value={form.accent_color} onChange={set("accent_color")} maxLength={7} aria-describedby="b-accent-help" />
                <div className="flex items-center gap-3 mt-2">
                  <input type="color" aria-label="Pick accent colour" value={hexOk ? form.accent_color : "#1f3d2f"} onChange={set("accent_color")} className="h-9 w-14 rounded border border-ink/20 bg-white" />
                  <span id="b-accent-help" className="text-xs text-ink/50">Used for headings, lines and table headers. It must be dark enough to read white text.</span>
                </div>
              </div>
              <div className="hidden md:block" />
              <TextField label="Receipt footer note" id="b-rnote" value={form.receipt_footer_note} onChange={set("receipt_footer_note")} maxLength={300} placeholder="e.g. Fees are not refundable." />
              <TextField label="Report card footer note" id="b-cnote" value={form.report_footer_note} onChange={set("report_footer_note")} maxLength={300} placeholder="e.g. Next term opens on 1 June." />
              <TextField label="Receipt signature line" id="b-rsig" value={form.receipt_signature_label} onChange={set("receipt_signature_label")} maxLength={60} required />
              <div />
              <TextField label="Report card, left signature" id="b-lsig" value={form.report_left_label} onChange={set("report_left_label")} maxLength={60} required />
              <TextField label="Report card, right signature" id="b-rsig2" value={form.report_right_label} onChange={set("report_right_label")} maxLength={60} required />
              <div className="md:col-span-2 flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={update.isPending || !hexOk}>{update.isPending ? "Saving…" : "Save changes"}</Button>
                {saved && <span role="status" className="text-sm text-chalkboard-light">Saved.</span>}
                {!hexOk && <span className="text-sm text-stamp">Enter a colour like #1f3d2f.</span>}
                {update.isError && <span role="alert" className="text-sm text-stamp">{errorMessage(update.error)}</span>}
              </div>
            </form>
          </Card>
          <Card className="lg:col-span-2">
            <h2 className="font-semibold text-ink">See how it looks</h2>
            <p className="text-sm text-ink/70 mb-3">Downloads a sample marked SAMPLE, made up of pretend pupil details, using what is saved above.</p>
            <div className="flex flex-wrap gap-3">
              <Button type="button" onClick={() => sample("receipt")} disabled={sampleBusy !== null}>{sampleBusy === "receipt" ? "Preparing…" : "Sample receipt"}</Button>
              <Button type="button" onClick={() => sample("report-card")} disabled={sampleBusy !== null}>{sampleBusy === "report-card" ? "Preparing…" : "Sample report card"}</Button>
            </div>
            {sampleError && <p role="alert" className="text-sm text-stamp mt-3">{sampleError}</p>}
          </Card>
        </div>
      )}
    </AppShell>
  );
}

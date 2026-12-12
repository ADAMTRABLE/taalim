import { useEffect, useMemo, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField } from "../components/ui/Field";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { useClassOptions } from "../lib/classOptions";
import { REPORT_CARD_PUBLISH_ROLES, canSee } from "../lib/roles";
import { useTerms } from "../lib/queries/academics";
import { downloadReportCard, usePublishReportCards, useReportCards } from "../lib/queries/reportCards";
import { useRoster } from "../lib/queries/roster";
import { useReportLayouts } from "../lib/queries/resultsReports";
import { errorMessage } from "../lib/queries/util";

export function ReportCardsPage() {
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const canPublish = canSee(role, REPORT_CARD_PUBLISH_ROLES);
  const terms = useTerms();
  const { options } = useClassOptions();
  const [termId, setTermId] = useState("");
  const [classKey, setClassKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");

  useEffect(() => {
    if (!termId && terms.data?.length) setTermId((terms.data.find((t) => t.is_current) ?? terms.data[0]).id);
  }, [terms.data, termId]);

  const cls = options.find((o) => o.value === classKey);
  const layouts = useReportLayouts();
  const [layout, setLayout] = useState("");
  const scope = { term: termId, stream: cls?.stream, classLevel: cls?.stream ? undefined : cls?.classLevel, layout: layout || undefined };
  const roster = useRoster(scope);
  const cards = useReportCards(termId);
  const publish = usePublishReportCards();

  // Newest version per pupil, limited to the chosen class.
  const rows = useMemo(() => {
    const latest = new Map<string, NonNullable<typeof cards.data>[number]>();
    for (const c of cards.data ?? []) {
      const have = latest.get(c.pupil);
      if (!have || c.version > have.version) latest.set(c.pupil, c);
    }
    return (roster.data ?? []).map((p) => ({ pupil: p, card: latest.get(p.id) }));
  }, [cards.data, roster.data]);
  const published = rows.filter((r) => r.card).length;

  async function download(id: string, name: string) {
    setBusy(id); setProblem("");
    try { await downloadReportCard(id, `report-card-${name.replace(/\s+/g, "-").toLowerCase()}.pdf`); }
    catch (e) { setProblem(errorMessage(e)); }
    finally { setBusy(null); }
  }
  function publishNow() {
    const again = published > 0;
    const msg = again
      ? `Publish report cards for ${cls?.label} again? Each pupil gets a new version; earlier versions are kept.`
      : `Publish report cards for ${cls?.label}? This locks the term’s results for every pupil in the class and makes the report cards visible to their parents.`;
    if (!window.confirm(msg)) return;
    setDone(""); publish.reset();
    const finished = (r: unknown) => setDone(`Published ${(r as unknown[]).length} report card${(r as unknown[]).length === 1 ? "" : "s"}.`);
    publish.mutate(scope, {
      onSuccess: finished,
      onError: (e) => {
        // Missing marks are a judgement call (an absent pupil is legitimate), so ask rather than block outright.
        const text = errorMessage(e);
        if (text.includes("missing marks") && window.confirm(`${text}\n\nPublish anyway, leaving those marks blank?`)) {
          publish.reset();
          publish.mutate({ ...scope, allowIncomplete: true }, { onSuccess: finished });
        }
      },
    });
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Report cards</h1>
      <p className="text-ink/60 text-sm mb-6">Publish a class’s report cards for a term, then print each one as a PDF. Compute every subject’s results in Marks first.</p>
      <Card className="mb-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <SelectField label="Term" id="rc-term" value={termId} onChange={setTermId} options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
          <SelectField label="Class" id="rc-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…" options={options.map((o) => ({ value: o.value, label: o.label }))} />
          <SelectField label="Report layout" id="rc-layout" value={layout} onChange={setLayout} placeholder="Term Report Card (default)" options={(layouts.data ?? []).filter((l) => l.is_active).map((l) => ({ value: l.id, label: l.name }))} />
          {canPublish && <Button onClick={publishNow} disabled={!termId || !cls || publish.isPending || (roster.data?.length ?? 0) === 0}>{publish.isPending ? "Publishing…" : published ? "Publish again" : "Publish report cards"}</Button>}
        </div>
        {!canPublish && <p className="text-xs text-ink/60 mt-3">Only the head teacher or school administrator publishes report cards. You can print the ones already published.</p>}
        {publish.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(publish.error)}</p>}
        {done && <p role="status" className="text-sm text-chalkboard-light mt-3">{done}</p>}
      </Card>
      {problem && <p role="alert" className="text-sm text-stamp mb-3">{problem}</p>}
      {!cls && <p className="text-sm text-ink/50">Choose a class to see its report cards.</p>}
      {cls && roster.data?.length === 0 && <p className="text-sm text-ink/40">No pupils are enrolled in this class.</p>}
      {cls && rows.length > 0 && (
        <Card className="p-0 overflow-hidden">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-6 py-3 font-semibold">Pupil</th><th className="px-6 py-3 font-semibold">Status</th><th className="px-6 py-3" />
            </tr></thead>
            <tbody className="divide-y divide-ink/5">
              {rows.map(({ pupil, card }) => (
                <tr key={pupil.id}>
                  <td className="px-6 py-3">{pupil.first_name} {pupil.last_name} <span className="text-ink/50">{pupil.admission_number}</span></td>
                  <td className="px-6 py-3 text-ink/70">{card ? `Published${card.version > 1 ? ` (version ${card.version})` : ""}` : "Not published"}</td>
                  <td className="px-6 py-3 text-right">
                    {card && <button className="text-chalkboard underline underline-offset-2" disabled={busy === card.id} onClick={() => download(card.id, `${pupil.first_name}-${pupil.last_name}`)}
                      aria-label={`Download report card for ${pupil.first_name} ${pupil.last_name}`}>{busy === card.id ? "Preparing…" : "Download PDF"}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </AppShell>
  );
}

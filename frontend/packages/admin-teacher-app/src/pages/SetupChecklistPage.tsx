import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { useSetupStatus, type SetupCheck } from "../lib/queries/setupStatus";

export function SetupChecklistPage() {
  const q = useSetupStatus();
  const d = q.data;
  const groups = d ? [...new Set(d.checks.map((c) => c.group))] : [];
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium mb-1">Setup checklist</h1>
      <p className="text-ink/60 text-sm mb-6">What the school must configure before the system works properly. A warning shows on every page until all <strong>required</strong> steps are done.</p>
      {q.isLoading && <p className="text-ink/50">Checking…</p>}
      {d && (
        <div className="max-w-3xl space-y-6">
          <Card>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-display text-xl">{d.ready ? "All required steps are done" : `${d.required_open} required step${d.required_open === 1 ? "" : "s"} to do`}</span>
              <span className="text-sm text-ink/60">{d.done} of {d.total} complete{d.recommended_open > 0 ? ` · ${d.recommended_open} recommended left` : ""}</span>
            </div>
            <div className="h-2 bg-ink/10 rounded-full mt-3 overflow-hidden" role="progressbar" aria-valuenow={d.done} aria-valuemax={d.total}>
              <div className="h-full bg-chalkboard-light" style={{ width: `${Math.round((d.done / d.total) * 100)}%` }} />
            </div>
          </Card>
          {groups.map((g) => (
            <section key={g}>
              <h2 className="font-display text-lg mb-2">{g}</h2>
              <ul className="space-y-2">
                {d.checks.filter((c) => c.group === g).map((c) => <Row key={c.key} c={c} />)}
              </ul>
            </section>
          ))}
        </div>
      )}
    </AppShell>
  );
}

function Row({ c }: { c: SetupCheck }) {
  const tone = c.done ? "text-chalkboard-light" : c.level === "required" ? "text-stamp" : "text-marigold";
  return (
    <li className="border border-ink/10 bg-white/60 rounded-sm px-4 py-3 flex items-start gap-3" data-done={c.done} data-level={c.level}>
      <span className={`font-bold ${tone}`} aria-hidden>{c.done ? "✓" : c.level === "required" ? "!" : "○"}</span>
      <div className="flex-1 text-sm">
        <div className="font-semibold">{c.title}{!c.done && <span className={`ml-2 text-xs uppercase ${tone}`}>{c.level}</span>}</div>
        <div className="text-ink/60">{c.detail}</div>
        {!c.done && <div className="text-xs text-ink/50 mt-0.5">Done by: {c.who}</div>}
      </div>
      {!c.done && <Link to={c.to} className="underline underline-offset-2 text-chalkboard text-sm whitespace-nowrap">Fix this →</Link>}
    </li>
  );
}

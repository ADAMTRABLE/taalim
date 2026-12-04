import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { useFeatures, useSetFeature, type ModuleKey } from "../lib/queries/modules";
import { errorMessage } from "../lib/queries/util";

const MODULES: { key: ModuleKey; name: string; blurb: string }[] = [
  { key: "transport", name: "Transport", blurb: "School bus routes and which pupils ride each one." },
  { key: "library", name: "Library", blurb: "A catalogue of books, lending to pupils, returns and overdue loans." },
  { key: "inventory", name: "Inventory", blurb: "Stock of supplies such as chalk and paper, with stock in and stock out." },
];

export function ModulesPage() {
  const features = useFeatures();
  const set = useSetFeature();
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Modules</h1>
      <p className="text-ink/60 text-sm mb-6">Most primary schools do not need these, so they start switched off. Turning one off hides it but keeps its records.</p>
      {features.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
      {set.isError && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(set.error)}</p>}
      <ul className="space-y-3 max-w-2xl">
        {MODULES.map((m) => {
          const on = features.data?.[m.key] === true;
          return (
            <li key={m.key}>
              <Card className="py-4 flex items-center justify-between gap-4">
                <div>
                  <h2 className="font-semibold text-ink">{m.name}</h2>
                  <p className="text-sm text-ink/70">{m.blurb}</p>
                </div>
                <label className="flex items-center gap-2 text-sm font-semibold text-ink shrink-0">
                  <input type="checkbox" role="switch" aria-label={`${m.name} module`} checked={on} disabled={!features.data || set.isPending}
                    onChange={(e) => set.mutate({ [m.key]: e.target.checked })} className="h-4 w-4 accent-[#1f3d2f]" />
                  {on ? "On" : "Off"}
                </label>
              </Card>
            </li>
          );
        })}
      </ul>
    </AppShell>
  );
}

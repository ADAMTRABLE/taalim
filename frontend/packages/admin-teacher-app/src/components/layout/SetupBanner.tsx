import { Link } from "react-router-dom";
import { useSetupStatus } from "../../lib/queries/setupStatus";

/** A standing warning, shown to the people who can fix it, until every required setup step is done. */
export function SetupBanner({ enabled }: { enabled: boolean }) {
  const q = useSetupStatus(enabled);
  if (!enabled || !q.data || q.data.required_open === 0) return null;
  const first = q.data.checks.filter((c) => c.level === "required" && !c.done).slice(0, 3).map((c) => c.title);
  return (
    <div role="alert" aria-label="Setup incomplete" className="bg-marigold/20 border-b border-marigold text-ink">
      <div className="max-w-5xl mx-auto px-4 sm:px-8 py-2.5 text-sm flex flex-wrap items-center gap-x-4 gap-y-1">
        <strong>Setup incomplete</strong>
        <span>{q.data.required_open} required step{q.data.required_open === 1 ? "" : "s"} still to do: {first.join(" · ")}{q.data.required_open > first.length ? "…" : ""}</span>
        <Link to="/setup-checklist" className="underline underline-offset-2 font-semibold">See the checklist →</Link>
      </div>
    </div>
  );
}

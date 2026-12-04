import { Fragment, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AppShell } from "../../components/layout/AppShell";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { enterSchoolSession } from "../../lib/platformSession";
import { usePlatformOverview, useOpenSchool, type PlatformSchoolRow, type SchoolStatus } from "../../lib/queries/platform";
import { errorMessage } from "../../lib/queries/util";
import { RegisterSchoolForm } from "./RegisterSchoolForm";
import { SchoolManager } from "./SchoolManager";

const STATUS_FILTERS: { value: SchoolStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "active", label: "Active" },
  { value: "suspended", label: "Suspended" },
  { value: "archived", label: "Archived" },
];

const stampClasses: Record<SchoolStatus, string> = {
  active: "border-chalkboard/40 text-chalkboard",
  suspended: "border-marigold-dark/60 text-marigold-dark",
  archived: "border-ink/25 text-ink/50",
};

export function StatusStamp({ status }: { status: SchoolStatus }) {
  return <span className={`inline-block border rounded-sm px-2 py-0.5 font-data text-xs ${stampClasses[status]}`}>{status}</span>;
}

const number = (n: number) => n.toLocaleString();
const day = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "Never";

function Figure({ label, value, note }: { label: string; value: number; note?: string }) {
  return (
    <div className="md:pl-6 md:first:pl-0 md:border-l md:first:border-l-0 border-ink/15">
      <dt className="text-sm text-ink/60">{label}</dt>
      <dd className="font-display text-5xl font-medium text-ink leading-none mt-1">{number(value)}</dd>
      {note && <dd className="font-data text-xs text-ink/50 mt-2">{note}</dd>}
    </div>
  );
}

export function PlatformDashboard() {
  const overview = usePlatformOverview();
  const openSchool = useOpenSchool();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<SchoolStatus | "all">("all");
  const [registering, setRegistering] = useState(false);
  const [managing, setManaging] = useState<string | null>(null);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (overview.data?.schools ?? []).filter(
      (s) =>
        (statusFilter === "all" || s.status === statusFilter) &&
        (!term || s.name.toLowerCase().includes(term) || s.short_code.toLowerCase().includes(term)),
    );
  }, [overview.data, search, statusFilter]);

  function open(row: PlatformSchoolRow) {
    openSchool.mutate(row.id, {
      onSuccess: (tokens) => {
        enterSchoolSession(tokens);
        navigate("/");
      },
    });
  }

  const totals = overview.data?.totals;

  return (
    <AppShell wide>
      <div className="flex flex-wrap items-end justify-between gap-4 mb-8">
        <div>
          <h1 className="font-display text-3xl font-medium text-ink">Schools on the platform</h1>
          <p className="text-ink/60 mt-1 max-w-xl">
            Every school is its own separate space. Here you see how each one is doing, and you can open one to set it up or help.
          </p>
        </div>
        <Button onClick={() => setRegistering((v) => !v)} aria-expanded={registering}>
          {registering ? "Close" : "Register a school"}
        </Button>
      </div>

      {registering && <RegisterSchoolForm onDone={() => setRegistering(false)} />}

      {overview.isLoading && <p className="text-sm text-ink/50" role="status">Loading…</p>}
      {overview.isError && (
        <p role="alert" className="text-stamp">Could not load the schools. {errorMessage(overview.error, "")}</p>
      )}

      {totals && (
        <>
          <dl className="grid grid-cols-2 md:grid-cols-4 gap-y-8 border-y border-ink/15 py-8 mb-3">
            <Figure label="Schools" value={totals.schools} note={`${totals.active} active, ${totals.suspended} suspended, ${totals.archived} archived`} />
            <Figure label="Pupils enrolled" value={totals.pupils} />
            <Figure label="Staff" value={totals.staff} />
            <Figure label="Parent accounts" value={totals.parent_accounts} />
          </dl>
          {overview.data && overview.data.tiers.length > 0 && (
            <p className="font-data text-xs text-ink/60 mb-10">
              Subscriptions:{" "}
              {overview.data.tiers.map((t, i) => (
                <span key={t.tier}>
                  {i > 0 && ", "}
                  {t.tier} {t.count}
                </span>
              ))}
            </p>
          )}

          <div className="flex flex-wrap items-end gap-4 mb-4">
            <div className="w-full sm:w-72">
              <TextField id="school-search" label="Find a school" placeholder="Name or code" value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div role="group" aria-label="Show schools by status" className="flex border border-ink/20 rounded-sm overflow-hidden">
              {STATUS_FILTERS.map((f) => (
                <button
                  key={f.value}
                  type="button"
                  aria-pressed={statusFilter === f.value}
                  onClick={() => setStatusFilter(f.value)}
                  className={`px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold ${
                    statusFilter === f.value ? "bg-chalkboard text-manila" : "bg-white text-ink/70 hover:text-ink"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          {openSchool.isError && <p role="alert" className="text-stamp text-sm mb-3">{errorMessage(openSchool.error)}</p>}

          <div className="overflow-x-auto border border-ink/10 bg-white/70 rounded-sm">
            <table className="w-full text-sm">
              <caption className="sr-only">Schools on the platform</caption>
              <thead>
                <tr className="text-left text-ink/60 border-b border-ink/15">
                  <th scope="col" className="font-semibold px-4 py-3">School</th>
                  <th scope="col" className="font-semibold px-4 py-3">Subscription</th>
                  <th scope="col" className="font-semibold px-4 py-3 text-right">Pupils</th>
                  <th scope="col" className="font-semibold px-4 py-3 text-right">Staff</th>
                  <th scope="col" className="font-semibold px-4 py-3 text-right">Parents</th>
                  <th scope="col" className="font-semibold px-4 py-3">Last sign-in</th>
                  <th scope="col" className="font-semibold px-4 py-3">Status</th>
                  <th scope="col" className="px-4 py-3"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-10 text-center text-ink/50">
                      {overview.data?.schools.length ? "No school matches that search." : "No schools yet. Register the first one."}
                    </td>
                  </tr>
                )}
                {rows.map((row) => (
                  <Fragment key={row.id}>
                    <tr className="border-b border-ink/10 align-middle">
                      <th scope="row" className="px-4 py-3 text-left font-normal">
                        <div className="font-semibold text-ink">{row.name}</div>
                        <div className="font-data text-xs text-ink/50">{row.short_code}</div>
                      </th>
                      <td className="px-4 py-3 text-ink/80">{row.subscription_tier}</td>
                      <td className="px-4 py-3 text-right font-data">{number(row.pupils)}</td>
                      <td className="px-4 py-3 text-right font-data">{number(row.staff)}</td>
                      <td className="px-4 py-3 text-right font-data">{number(row.parent_accounts)}</td>
                      <td className="px-4 py-3 text-ink/70">{day(row.last_sign_in)}</td>
                      <td className="px-4 py-3"><StatusStamp status={row.status} /></td>
                      <td className="px-4 py-3">
                        <div className="flex gap-2 justify-end">
                          <Button
                            onClick={() => open(row)}
                            disabled={row.status === "archived" || openSchool.isPending}
                            title={row.status === "archived" ? "Reactivate this school to open it" : undefined}
                          >
                            {openSchool.isPending && openSchool.variables === row.id ? "Opening…" : "Open"}
                          </Button>
                          <Button
                            variant="secondary"
                            aria-expanded={managing === row.id}
                            onClick={() => setManaging(managing === row.id ? null : row.id)}
                          >
                            Manage
                          </Button>
                        </div>
                      </td>
                    </tr>
                    {managing === row.id && (
                      <tr className="border-b border-ink/10 bg-manila/60">
                        <td colSpan={8} className="px-4 py-6">
                          <SchoolManager row={row} tierOptions={(overview.data?.tiers ?? []).map((t) => t.tier)} onClose={() => setManaging(null)} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-ink/50 mt-3 max-w-2xl">
            These numbers are counts only. To see a school's own records you open it, and that is written to the school's audit log under your name.
          </p>
        </>
      )}
    </AppShell>
  );
}

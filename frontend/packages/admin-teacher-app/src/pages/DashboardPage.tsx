import { Link } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { StatTile } from "../components/charts/StatTile";
import { ChartFrame } from "../components/charts/ChartFrame";
import { HBarChart } from "../components/charts/HBarChart";
import { StackedBar } from "../components/charts/StackedBar";
import { api } from "../lib/apiClient";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { ACADEMIC_REPORT_ROLES, ADMIN_REPORT_ROLES, ATTENDANCE_REPORT_ROLES, FINANCE_REPORT_ROLES, canSee } from "../lib/roles";
import { useSubjects, useTerms } from "../lib/queries/academics";
import {
  useDailyAttendance, useFeeCollection, useOutstanding, usePaymentMethods, usePupilRegister, useSubjectPerformances,
} from "../lib/queries/reports";
import { formatUGX } from "../lib/money";

interface SchoolSummary { name: string; short_code: string; status: string }

const today = () => new Date().toLocaleDateString("en-CA");
const METHOD_LABEL: Record<string, string> = { cash: "Cash", bank: "Bank", mobile_money: "Mobile money" };
// One fixed colour per status, always: colour follows the entity, never its rank.
const STATUS_SEGMENTS = [
  { key: "present", label: "Present", color: "var(--viz-1)" },
  { key: "absent", label: "Absent", color: "var(--viz-2)" },
  { key: "late", label: "Late", color: "var(--viz-3)" },
  { key: "excused", label: "Excused", color: "var(--viz-4)" },
] as const;

export function DashboardPage() {
  const tokens = useAuthStore((s) => s.tokens);
  const [school, setSchool] = useState<SchoolSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const claims = tokens ? decodeJwtClaims(tokens.access) : null;
  // Signed in as the platform administrator but not inside a school. Once a school is opened the usual dashboard shows.
  const isPlatformAdmin = claims?.role === "platform_super_admin" && !claims?.school_id;

  useEffect(() => {
    if (isPlatformAdmin) { setIsLoading(false); return; }
    let cancelled = false;
    api.GET("/api/v1/schools/me/").then(({ data, error: apiError }) => {
      if (cancelled) return;
      if (apiError) setError("Could not load your school's details.");
      else if (data) setSchool(data as SchoolSummary);
      setIsLoading(false);
    });
    return () => { cancelled = true; };
  }, [isPlatformAdmin]);

  return (
    <AppShell>
      {isLoading ? (
        <p className="text-ink/50 text-sm">Loading…</p>
      ) : isPlatformAdmin ? (
        <>
          <h1 className="font-display text-3xl font-medium text-ink mb-2">Welcome, Platform Administrator</h1>
          <p className="text-ink/60 mb-4">You're signed in without a school. Create a school or open one to work inside it.</p>
          <Link className="underline underline-offset-2 text-chalkboard" to="/platform">Go to Schools →</Link>
        </>
      ) : error ? (
        <p role="alert" className="text-stamp">{error}</p>
      ) : school ? (
        <>
          <p className="font-data text-xs tracking-wide uppercase text-marigold mb-2">{claims?.role?.replace(/_/g, " ")}</p>
          <h1 className="font-display text-3xl font-medium text-ink mb-1">{school.name}</h1>
          <p className="text-ink/50 font-data text-sm mb-8">{school.short_code}</p>
          <Overview role={claims?.role} />
        </>
      ) : null}
    </AppShell>
  );
}

function Overview({ role }: { role?: string }) {
  const terms = useTerms();
  const subjects = useSubjects();
  const term = terms.data?.find((t) => t.is_current) ?? terms.data?.[0];
  const showAttendance = canSee(role, ATTENDANCE_REPORT_ROLES);
  const showFinance = canSee(role, FINANCE_REPORT_ROLES);
  const showAcademic = canSee(role, ACADEMIC_REPORT_ROLES);
  const showRegister = canSee(role, ADMIN_REPORT_ROLES);

  const date = today();
  const attendance = useDailyAttendance(date, {}, showAttendance);
  const fees = useFeeCollection(term?.id, showFinance);
  const outstanding = useOutstanding(term?.id, showFinance);
  const methods = usePaymentMethods(term?.id, showFinance);
  const register = usePupilRegister(showRegister);
  const performances = useSubjectPerformances(term?.id, subjects.data ?? [], showAcademic);

  const counts = attendance.data?.counts ?? {};
  const marked = Object.values(counts).reduce((a, b) => a + b, 0);
  const attended = counts.present ?? 0; // same definition as the attendance reports: only "present" counts (late is shown separately)
  const outstandingRows = useMemo(() => (outstanding.data ?? []).filter((r) => r.outstanding_minor_units > 0), [outstanding.data]);
  const totalOutstanding = outstandingRows.reduce((s, r) => s + r.outstanding_minor_units, 0);
  const subjectRows = performances
    .map((q) => q.data)
    .filter((d): d is NonNullable<typeof d> => Boolean(d) && d!.average_score !== null && d!.pupil_count > 0)
    .map((d) => ({ label: d.subject, value: Number(d.average_score), detail: `${d.pupil_count} pupils · pass rate ${d.pass_rate_percent ?? "—"}%` }));

  const tiles: { label: string; value: string; note?: string }[] = [];
  if (showRegister && register.data) tiles.push({ label: "Pupils enrolled", value: String(register.data.length) });
  if (showAttendance) tiles.push({ label: "Present today", value: marked ? `${Math.round((attended / marked) * 100)}%` : "—", note: marked ? `${attended} of ${marked} marked${counts.late ? ` · ${counts.late} late` : ""}` : "No register marked yet today" });
  if (showFinance && fees.data) {
    tiles.push({ label: `Fees collected · ${fees.data.term}`, value: fees.data.collection_rate_percent === null ? "—" : `${fees.data.collection_rate_percent}%`, note: `${formatUGX(fees.data.total_collected_minor_units)} of ${formatUGX(fees.data.total_invoiced_minor_units)}` });
    tiles.push({ label: "Outstanding", value: formatUGX(totalOutstanding), note: `${outstandingRows.length} pupil${outstandingRows.length === 1 ? "" : "s"} owe fees` });
  }

  if (!showAttendance && !showFinance && !showAcademic && !showRegister) {
    return <p className="text-ink/70 text-sm max-w-md">Use the navigation above to get started.</p>;
  }

  return (
    <div className="space-y-6">
      {tiles.length > 0 && <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">{tiles.map((t) => <StatTile key={t.label} {...t} />)}</div>}

      <nav aria-label="Drill down" className="flex flex-wrap gap-4 text-sm">
        {showAttendance && <Link className="underline underline-offset-2 text-chalkboard" to="/attendance">Attendance register →</Link>}
        {showFinance && <Link className="underline underline-offset-2 text-chalkboard" to="/reports">Who owes fees →</Link>}
        {showFinance && <Link className="underline underline-offset-2 text-chalkboard" to="/fees">Fees and payments →</Link>}
        {showAcademic && <Link className="underline underline-offset-2 text-chalkboard" to="/reports">Class results →</Link>}
        {showRegister && <Link className="underline underline-offset-2 text-chalkboard" to="/pupils">Pupil register →</Link>}
      </nav>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {showAttendance && (
          <ChartFrame
            title="Attendance today" subtitle={`School-wide register for ${date}`}
            empty={marked === 0 ? "No attendance has been marked today." : undefined}
            table={{ headers: ["Status", "Pupils"], rows: STATUS_SEGMENTS.map((s) => [s.label, counts[s.key] ?? 0]) }}
          >
            <StackedBar segments={STATUS_SEGMENTS.map((s) => ({ ...s, value: counts[s.key] ?? 0 }))} />
          </ChartFrame>
        )}
        {showAcademic && (
          <ChartFrame
            title="Average score by subject" subtitle={term ? `${term.name} · computed term results` : undefined}
            empty={subjectRows.length === 0 ? "No computed results yet this term." : undefined}
            table={{ headers: ["Subject", "Average"], rows: subjectRows.map((r) => [r.label, r.value.toFixed(1)]) }}
          >
            <HBarChart data={subjectRows} max={100} format={(n) => n.toFixed(1)} />
          </ChartFrame>
        )}
        {showFinance && (
          <ChartFrame
            title="Collections by method" subtitle={term ? `${term.name} · confirmed payments` : undefined}
            empty={(methods.data ?? []).length === 0 ? "No confirmed payments this term." : undefined}
            table={{ headers: ["Method", "Total", "Payments"], rows: (methods.data ?? []).map((m) => [METHOD_LABEL[m.method] ?? m.method, formatUGX(m.total), m.count]) }}
          >
            <HBarChart
              data={(methods.data ?? []).map((m) => ({ label: METHOD_LABEL[m.method] ?? m.method, value: m.total, detail: `${m.count} payment${m.count === 1 ? "" : "s"}` }))}
              format={formatUGX}
            />
          </ChartFrame>
        )}
        {showFinance && (
          <ChartFrame
            title="Largest balances owed" subtitle="Top 5 pupils by outstanding fees"
            empty={outstandingRows.length === 0 ? "Nobody owes fees right now." : undefined}
            table={{ headers: ["Pupil", "Outstanding"], rows: outstandingRows.slice(0, 5).map((r) => [r.pupil, formatUGX(r.outstanding_minor_units)]) }}
          >
            <HBarChart data={outstandingRows.slice(0, 5).map((r) => ({ label: r.pupil, value: r.outstanding_minor_units }))} format={formatUGX} color="var(--viz-2)" />
          </ChartFrame>
        )}
      </div>
    </div>
  );
}

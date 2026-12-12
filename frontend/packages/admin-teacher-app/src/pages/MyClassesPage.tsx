import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { errorMessage } from "../lib/queries/util";
import { useMyClasses } from "../lib/queries/teaching";

export function MyClassesPage() {
  const mine = useMyClasses();
  const d = mine.data;
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">My classes</h1>
      <p className="text-ink/60 text-sm mb-6">{d ? `Your subjects and classes for ${d.term_name}.` : "Your subjects and classes this term."}</p>
      {mine.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(mine.error)}</p>}
      {d && (
        <div className="space-y-4 max-w-4xl">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[["Classes", d.classes], ["Subjects", d.subjects], ["Pupils", d.pupils], ["Periods/week", d.periods_per_week]].map(([k, v]) => (
              <Card key={String(k)}><div className="text-xs uppercase tracking-wide text-ink/50">{k}</div><div className="font-data text-2xl text-ink">{v}</div></Card>
            ))}
          </div>
          {d.class_teacher_of.length > 0 && <p className="text-sm text-chalkboard-light font-semibold">You are the class teacher of {d.class_teacher_of.join(", ")}.</p>}
          {d.assignments.length === 0 ? (
            <Card><p className="text-sm text-ink/60">You have not been assigned any classes for this term yet. Ask the administrator to assign them.</p></Card>
          ) : (
            <Card className="p-0 overflow-hidden">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
                  <th className="px-4 py-3 font-semibold">Class</th><th className="px-4 py-3 font-semibold">Subject</th><th className="px-4 py-3 font-semibold">Pupils</th><th className="px-4 py-3 font-semibold"></th>
                </tr></thead>
                <tbody className="divide-y divide-ink/5">
                  {d.assignments.map((a) => (
                    <tr key={a.id}>
                      <td className="px-4 py-3 font-semibold">{a.class_label}{a.is_class_teacher && <span className="ml-2 text-xs text-chalkboard-light">Class teacher</span>}</td>
                      <td className="px-4 py-3">{a.subject}</td><td className="px-4 py-3 font-data">{a.pupils}</td>
                      <td className="px-4 py-3 text-right space-x-3 whitespace-nowrap">
                        {["/pupils|Pupils", "/attendance|Attendance", "/marks|Marks", "/timetable|Timetable"].map((x) => { const [to, label] = x.split("|"); return <Link key={to} className="underline underline-offset-2 text-chalkboard" to={to}>{label}</Link>; })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </div>
      )}
    </AppShell>
  );
}

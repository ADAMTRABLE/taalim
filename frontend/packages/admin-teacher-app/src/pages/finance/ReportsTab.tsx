import { useEffect, useState } from "react";
import { Card } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { useTerms, useAcademicYears } from "../../lib/queries/academics";
import { useArrears, useCollections } from "../../lib/queries/finance";
import { Exports, n } from "./Bits";

function useTermChoice() {
  const terms = useTerms();
  const years = useAcademicYears();
  const [term, setTerm] = useState("");
  useEffect(() => { if (!term && terms.data?.length) setTerm((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, term]);
  const yearName = (id: string) => years.data?.find((y) => y.id === id)?.name ?? "";
  return { term, setTerm, options: (terms.data ?? []).map((t) => ({ value: t.id, label: `${yearName(t.academic_year)} ${t.name}` })) };
}

export function CollectionsTab() {
  const { term, setTerm, options } = useTermChoice();
  const q = useCollections(term);
  const th = "px-3 py-3 text-right";
  return (
    <>
      <div className="flex flex-wrap items-end gap-4 mb-4">
        <SelectField label="Term" id="co-term" value={term} onChange={setTerm} options={options} />
        {term && <Exports path="/api/v1/finance/collections/" query={{ term }} name="collections-by-class" />}
      </div>
      <Card className="p-0 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-3 py-3">Class</th><th className={th}>Pupils</th><th className={th}>Fees billed</th><th className={th}>Discounts</th><th className={th}>Brought fwd</th><th className={th}>Carried out</th><th className={th}>Total due</th><th className={th}>Collected</th><th className={th}>Balance</th><th className={th}>%</th></tr></thead>
          <tbody className="divide-y divide-ink/5">
            {q.data && [...q.data.rows, q.data.total].map((r, i, a) => (
              <tr key={r.class} className={i === a.length - 1 ? "font-semibold bg-ink/5" : ""}>
                <td className="px-3 py-2">{r.class}</td>
                {[r.pupils, r.fees_billed, r.discounts, r.brought_forward, r.carried_out, r.total_due, r.collected, r.balance].map((v, j) => <td key={j} className="px-3 py-2 text-right font-data">{n(v)}</td>)}
                <td className="px-3 py-2 text-right font-data">{r.rate === null ? "—" : `${r.rate}%`}</td>
              </tr>
            ))}
            {q.data?.rows.length === 0 && <tr><td colSpan={10} className="px-4 py-6 text-ink/50">No invoices for this term.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

export function ArrearsTab() {
  const { term, setTerm, options } = useTermChoice();
  const [all, setAll] = useState(true);
  const q = useArrears(all ? "" : term);
  return (
    <>
      <div className="flex flex-wrap items-end gap-4 mb-4">
        <SelectField label="Show" id="ar-scope" value={all ? "all" : "term"} onChange={(v) => setAll(v === "all")} options={[{ value: "all", label: "Everything owed" }, { value: "term", label: "One term only" }]} />
        {!all && <SelectField label="Term" id="ar-term" value={term} onChange={setTerm} options={options} />}
        <Exports path="/api/v1/finance/arrears/" query={all ? {} : { term }} name="fee-arrears" />
      </div>
      {q.data && <p className="text-sm text-ink/70 mb-3">{q.data.pupils} pupils owe <strong className="font-data">UGX {n(q.data.total)}</strong>.</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Class</th><th className="px-4 py-3">Pupil</th><th className="px-4 py-3">Parent phone</th><th className="px-4 py-3">Oldest unpaid</th><th className="px-4 py-3 text-right">Balance</th></tr></thead>
          <tbody className="divide-y divide-ink/5">
            {q.data?.rows.map((r) => <tr key={r.admission_number}><td className="px-4 py-2">{r.class}</td><td className="px-4 py-2">{r.pupil}<div className="font-data text-xs text-ink/50">{r.admission_number}</div></td><td className="px-4 py-2 font-data">{r.parent_phone || "—"}</td><td className="px-4 py-2">{r.oldest_term}{r.terms_owing > 1 ? ` (+${r.terms_owing - 1})` : ""}</td><td className="px-4 py-2 text-right font-data">{n(r.balance)}</td></tr>)}
            {q.data?.rows.length === 0 && <tr><td colSpan={5} className="px-4 py-6 text-ink/50">Nobody owes anything.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

import { useEffect, useState } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { PupilPicker } from "../../components/PupilPicker";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { useAcademicYears, useTerms } from "../../lib/queries/academics";
import { useApplyCarry, useCarryPreview, useOpeningBalance } from "../../lib/queries/finance";
import { errorMessage } from "../../lib/queries/util";
import { parseUGX } from "../../lib/money";
import { n } from "./Bits";

export function CarryForwardTab() {
  const role = decodeJwtClaims(useAuthStore((s) => s.tokens)?.access ?? "")?.role;
  const canApply = role === "school_admin" || role === "head_teacher";
  const terms = useTerms();
  const years = useAcademicYears();
  const [term, setTerm] = useState("");
  useEffect(() => { if (!term && terms.data?.length) setTerm((terms.data.find((t) => t.is_current) ?? terms.data[0]).id); }, [terms.data, term]);
  const options = (terms.data ?? []).map((t) => ({ value: t.id, label: `${years.data?.find((y) => y.id === t.academic_year)?.name ?? ""} ${t.name}` }));
  const preview = useCarryPreview(term);
  const apply = useApplyCarry();
  const [done, setDone] = useState<string | null>(null);
  const total = (preview.data ?? []).reduce((a, r) => a + r.amount, 0);

  return (
    <>
      <p className="text-sm text-ink/60 mb-4">At the start of a term, move what pupils still owe from earlier terms onto this term's bill so parents see one balance. Nothing is forgiven: the old bill shows as settled, the new bill gets an "Arrears brought forward" line for the same amount.</p>
      <div className="flex flex-wrap items-end gap-4 mb-4">
        <SelectField label="Bring arrears into" id="cf-term" value={term} onChange={(v) => { setTerm(v); setDone(null); }} options={options} />
        {canApply && preview.data && preview.data.length > 0 && (
          <Button disabled={apply.isPending} onClick={() => apply.mutate({ term }, { onSuccess: (r) => setDone(`Moved UGX ${n((r as { amount: number }).amount)} for ${(r as { pupils: number }).pupils} pupils.`) })}>{apply.isPending ? "Moving…" : `Bring forward UGX ${n(total)}`}</Button>
        )}
      </div>
      {done && <p role="status" className="text-sm text-chalkboard mb-3">{done}</p>}
      {apply.error && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(apply.error)}</p>}
      {!canApply && <p className="text-xs text-ink/50 mb-3">A head teacher or administrator applies this.</p>}
      <Card className="p-0 overflow-hidden mb-8">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Pupil</th><th className="px-4 py-3">From</th><th className="px-4 py-3 text-right">Owed</th></tr></thead>
          <tbody className="divide-y divide-ink/5">
            {preview.data?.map((r) => <tr key={r.pupil_id}><td className="px-4 py-2">{r.pupil}<div className="font-data text-xs text-ink/50">{r.admission_number}</div></td><td className="px-4 py-2">{r.from_terms}</td><td className="px-4 py-2 text-right font-data">{n(r.amount)}</td></tr>)}
            {preview.data?.length === 0 && <tr><td colSpan={3} className="px-4 py-6 text-ink/50">Nothing to bring forward into this term.</td></tr>}
          </tbody>
        </table>
      </Card>
      {canApply && <Opening term={term} />}
    </>
  );
}

function Opening({ term }: { term: string }) {
  const [pupil, setPupil] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const m = useOpeningBalance();
  return (
    <Card>
      <h2 className="font-display text-lg mb-1">Opening balance from a previous system</h2>
      <p className="text-sm text-ink/60 mb-4">For fees a pupil owed before this system was used. It is added to their bill for the term chosen above. Generate that term's invoices first.</p>
      <form className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end" onSubmit={(e) => { e.preventDefault(); const a = parseUGX(amount); if (a) m.mutate({ pupil, term, amount: a, note }, { onSuccess: () => { setAmount(""); setNote(""); setPupil(""); } }); }}>
        <div className="col-span-2"><PupilPicker id="ob-pupil" value={pupil} onChange={setPupil} /></div>
        <TextField label="Amount owed (UGX)" id="ob-amount" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        <TextField label="Note (e.g. Term 3 2025)" id="ob-note" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="col-span-2 md:col-span-4"><Button type="submit" disabled={m.isPending || !pupil}>{m.isPending ? "Saving…" : "Add opening balance"}</Button></div>
      </form>
      {m.isSuccess && <p role="status" className="text-sm text-chalkboard mt-3">Opening balance added.</p>}
      {m.error && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(m.error)}</p>}
    </Card>
  );
}

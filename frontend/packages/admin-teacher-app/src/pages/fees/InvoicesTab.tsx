import { Fragment, useState } from "react";
import { Card } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { StatusBadge } from "../../components/ui/Badge";
import { useTerms } from "../../lib/queries/academics";
import { useInvoices } from "../../lib/queries/fees";
import { useAllPupils } from "../../lib/queries/roster";
import { formatUGX } from "../../lib/money";
import { errorMessage } from "../../lib/queries/util";

export function InvoicesTab() {
  const terms = useTerms();
  const pupils = useAllPupils();
  const [term, setTerm] = useState("");
  const [status, setStatus] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const invoices = useInvoices({ term, status });
  const pupilName = new Map((pupils.data ?? []).map((p) => [p.id, `${p.first_name} ${p.last_name}`]));
  const rows = invoices.data ?? [];
  const totals = rows.filter((i) => i.status !== "void").reduce(
    (t, i) => ({ billed: t.billed + i.total_amount_minor_units, paid: t.paid + i.paid_minor_units, owed: t.owed + i.balance_minor_units }),
    { billed: 0, paid: 0, owed: 0 },
  );

  return (
    <>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
        <SelectField label="Term" id="inv-term" value={term} onChange={setTerm} placeholder="All terms"
          options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
        <SelectField label="Status" id="inv-status" value={status} onChange={setStatus} placeholder="Any status"
          options={["open", "partially_paid", "paid", "void"].map((s) => ({ value: s, label: s.replace(/_/g, " ") }))} />
        <div className="md:col-span-2 flex items-end justify-end gap-6 text-sm">
          <Stat label="Billed" value={totals.billed} /><Stat label="Collected" value={totals.paid} /><Stat label="Outstanding" value={totals.owed} strong />
        </div>
      </div>
      {invoices.error && <p role="alert" className="text-sm text-stamp mb-4">{errorMessage(invoices.error)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-6 py-3 font-semibold">Pupil</th><th className="px-6 py-3 font-semibold">Total</th>
              <th className="px-6 py-3 font-semibold">Paid</th><th className="px-6 py-3 font-semibold">Balance</th><th className="px-6 py-3 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {rows.map((inv) => (
              <Fragment key={inv.id}>
                <tr onClick={() => setOpenId(openId === inv.id ? null : inv.id)} className="cursor-pointer hover:bg-ink/[0.02]">
                  <td className="px-6 py-3">{pupilName.get(inv.pupil) ?? "—"}</td>
                  <td className="px-6 py-3 font-data">{formatUGX(inv.total_amount_minor_units)}</td>
                  <td className="px-6 py-3 font-data">{formatUGX(inv.paid_minor_units)}</td>
                  <td className="px-6 py-3 font-data font-semibold">{formatUGX(inv.balance_minor_units)}</td>
                  <td className="px-6 py-3"><StatusBadge status={inv.status} /></td>
                </tr>
                {openId === inv.id && (
                  <tr><td colSpan={5} className="px-6 pb-4 bg-white/40">
                    <ul className="text-sm divide-y divide-ink/5">
                      {inv.lines.map((l) => (
                        <li key={l.id} className="flex justify-between py-1.5">
                          <span>{l.description}{l.line_type !== "structure" && <span className="ml-2 text-xs uppercase text-ink/40">{l.line_type}</span>}</span>
                          <span className="font-data">{formatUGX(l.amount_minor_units)}</span>
                        </li>
                      ))}
                    </ul>
                  </td></tr>
                )}
              </Fragment>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="px-6 py-6 text-center text-ink/40">No invoices match. Publish a fee structure and generate invoices first.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function Stat({ label, value, strong }: { label: string; value: number; strong?: boolean }) {
  return (
    <div className="text-right">
      <div className="text-xs uppercase tracking-wide text-ink/50">{label}</div>
      <div className={`font-data ${strong ? "font-semibold text-ink" : "text-ink/70"}`}>{formatUGX(value)}</div>
    </div>
  );
}

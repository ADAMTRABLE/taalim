import { useEffect, useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { StatusBadge } from "../../components/ui/Badge";
import { PupilPicker } from "../../components/PupilPicker";
import { useInvoices, usePupilBalance } from "../../lib/queries/fees";
import { useTerms } from "../../lib/queries/academics";
import { downloadReceipt } from "../../lib/queries/reportCards";
import { useApplyCredit, useInitiateMobileMoney, usePayments, useRecordPayment, useReversePayment } from "../../lib/queries/payments";
import { useAllPupils } from "../../lib/queries/roster";
import { errorMessage } from "../../lib/queries/util";
import { formatUGX, parseUGX } from "../../lib/money";

export function PaymentsTab() {
  const pupils = useAllPupils();
  const [status, setStatus] = useState("");
  const [method, setMethod] = useState("");
  const payments = usePayments({ status, method });
  const reverse = useReversePayment();
  const [reversing, setReversing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [printing, setPrinting] = useState<string | null>(null);
  const [printError, setPrintError] = useState("");
  async function print(id: string, number: string) {
    setPrinting(id); setPrintError("");
    try { await downloadReceipt(id, `receipt-${number}.pdf`); } catch (e) { setPrintError(errorMessage(e)); } finally { setPrinting(null); }
  }
  const pupilName = new Map((pupils.data ?? []).map((p) => [p.id, `${p.first_name} ${p.last_name}`]));

  return (
    <>
      <RecordPaymentForm />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <SelectField label="Status" id="pay-status" value={status} onChange={setStatus} placeholder="Any status"
          options={["pending", "confirmed", "failed", "reversed"].map((s) => ({ value: s, label: s }))} />
        <SelectField label="Method" id="pay-method" value={method} onChange={setMethod} placeholder="Any method"
          options={[{ value: "cash", label: "Cash" }, { value: "bank", label: "Bank" }, { value: "mobile_money", label: "Mobile money" }]} />
      </div>
      {printError && <p role="alert" className="text-sm text-stamp mb-4">{printError}</p>}
      {payments.error && <p role="alert" className="text-sm text-stamp mb-4">{errorMessage(payments.error)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-6 py-3 font-semibold">Receipt</th><th className="px-6 py-3 font-semibold">Pupil</th>
              <th className="px-6 py-3 font-semibold">Amount</th><th className="px-6 py-3 font-semibold">Kept as credit</th><th className="px-6 py-3 font-semibold">Method</th>
              <th className="px-6 py-3 font-semibold">Status</th><th />
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {payments.data?.map((p) => (
              <tr key={p.id}>
                <td className="px-6 py-3 font-data text-ink/70">{p.receipt?.receipt_number ?? "—"}</td>
                <td className="px-6 py-3">{pupilName.get(p.pupil) ?? "—"}</td>
                <td className="px-6 py-3 font-data">{formatUGX(p.amount_minor_units)}</td>
                <td className="px-6 py-3 font-data text-ink/70">{p.unallocated_minor_units > 0 ? formatUGX(p.unallocated_minor_units) : "—"}</td>
                <td className="px-6 py-3 capitalize">{p.method.replace(/_/g, " ")}</td>
                <td className="px-6 py-3"><StatusBadge status={p.status} /></td>
                <td className="px-6 py-3 text-right">
                  {p.receipt && reversing !== p.id && (
                    <button onClick={() => print(p.id, p.receipt!.receipt_number)} disabled={printing === p.id} className="text-xs text-chalkboard underline mr-3" aria-label={`Download receipt ${p.receipt.receipt_number} as PDF`}>{printing === p.id ? "Preparing…" : "Receipt PDF"}</button>
                  )}
                  {p.status === "confirmed" && reversing !== p.id && (
                    <button onClick={() => { setReversing(p.id); setReason(""); }} className="text-xs text-stamp underline" aria-label={`Reverse payment ${p.receipt?.receipt_number ?? p.id}`}>Reverse</button>
                  )}
                  {reversing === p.id && (
                    <form className="flex items-center justify-end gap-2" onSubmit={(e) => {
                      e.preventDefault();
                      reverse.mutate({ id: p.id, reason }, { onSuccess: () => setReversing(null) });
                    }}>
                      <input aria-label="Reason for reversal" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason" required
                        className="border border-ink/20 rounded-sm px-2 py-1 text-xs w-40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold" />
                      <Button type="submit" variant="danger" disabled={reverse.isPending}>Confirm</Button>
                      <button type="button" onClick={() => setReversing(null)} className="text-xs underline text-ink/60">Cancel</button>
                    </form>
                  )}
                  {reversing === p.id && reverse.error && <div role="alert" className="text-xs text-stamp mt-1">{errorMessage(reverse.error)}</div>}
                </td>
              </tr>
            ))}
            {payments.data?.length === 0 && <tr><td colSpan={7} className="px-6 py-6 text-center text-ink/40">No payments recorded.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function RecordPaymentForm() {
  const record = useRecordPayment();
  // One reference per distinct form: a double-click or a retry after a dropped connection is recognised by the server and recorded once.
  const [reference, setReference] = useState(() => crypto.randomUUID());
  const mobile = useInitiateMobileMoney();
  const [pupil, setPupil] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"cash" | "bank">("cash");
  useEffect(() => { setReference(crypto.randomUUID()); }, [pupil, amount, method]);
  const [amountError, setAmountError] = useState("");
  const [done, setDone] = useState("");
  const balance = usePupilBalance(pupil || undefined);
  const previewN = parseUGX(amount);

  function parsed(): number | null {
    const n = parseUGX(amount);
    setAmountError(n === null ? "Enter a whole number of shillings, e.g. 150,000." : "");
    return n;
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    const n = parsed();
    if (n === null) return;
    setDone(""); record.reset(); mobile.reset();
    record.mutate({ pupil, amount_minor_units: n, method, client_reference: reference }, {
      onSuccess: (p) => { setReference(crypto.randomUUID()); setAmount(""); setDone(`Recorded ${formatUGX(n)}${(p as { receipt?: { receipt_number: string } | null }).receipt ? ` — receipt ${(p as { receipt: { receipt_number: string } }).receipt.receipt_number}` : ""}.`); },
    });
  }
  function startMobile() {
    const n = parsed();
    if (n === null || !pupil) return;
    setDone(""); record.reset(); mobile.reset();
    mobile.mutate({ pupil, amount_minor_units: n }, {
      onSuccess: () => setDone(`Mobile-money request for ${formatUGX(n)} created and marked pending. It will confirm when the provider reports payment.`),
    });
  }

  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg font-medium text-ink mb-4">Record a payment</h2>
      <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-4 gap-4 items-start">
        <div className="md:col-span-2"><PupilPicker id="pay-pupil" value={pupil} onChange={setPupil} /></div>
        <TextField label="Amount (UGX)" id="pay-amount" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="150,000" required />
        <SelectField label="Method" id="pay-record-method" value={method} onChange={(v) => setMethod(v as "cash" | "bank")}
          options={[{ value: "cash", label: "Cash" }, { value: "bank", label: "Bank deposit" }]} />
        {pupil && (
          <p className="md:col-span-4 text-sm text-ink/70" aria-live="polite">
            Outstanding balance: <b className="font-data text-ink">{balance.isLoading ? "…" : formatUGX(balance.data?.outstanding_minor_units)}</b>
            {(balance.data?.credit_minor_units ?? 0) > 0 && <> · Credit held: <b className="font-data text-ink">{formatUGX(balance.data?.credit_minor_units)}</b></>}
          </p>
        )}
        {pupil && balance.data && previewN !== null && previewN > balance.data.outstanding_minor_units && (
          <p className="md:col-span-4 text-sm text-chalkboard-light" role="status">
            {formatUGX(previewN - balance.data.outstanding_minor_units)} is more than is owed. It will be kept as credit and can be applied to any of this pupil’s bills.
          </p>
        )}
        <div className="md:col-span-4 flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={record.isPending || !pupil}>{record.isPending ? "Recording…" : "Record payment"}</Button>
          <Button type="button" variant="secondary" onClick={startMobile} disabled={mobile.isPending || !pupil}>Start mobile-money payment</Button>
          {(amountError || record.error || mobile.error) && (
            <span role="alert" className="text-sm text-stamp">{amountError || errorMessage(record.error ?? mobile.error)}</span>
          )}
          {done && <span role="status" className="text-sm text-chalkboard-light">{done}</span>}
        </div>
      </form>
      {pupil && (balance.data?.credit_minor_units ?? 0) > 0 && <ApplyCreditPanel pupil={pupil} credit={balance.data!.credit_minor_units} />}
    </Card>
  );
}

/** Spend a pupil's credit on any of their open bills (oldest first unless one is chosen). */
function ApplyCreditPanel({ pupil, credit }: { pupil: string; credit: number }) {
  const apply = useApplyCredit();
  const terms = useTerms();
  const invoices = useInvoices({ pupil }, true);
  const [bill, setBill] = useState("");
  const [amount, setAmount] = useState("");
  const [msg, setMsg] = useState("");
  const termName = new Map((terms.data ?? []).map((t) => [t.id, t.name]));
  const open = (invoices.data ?? []).filter((i) => i.status !== "void" && i.balance_minor_units > 0);
  const chosen = open.find((i) => i.id === bill);

  function submit(e: FormEvent) {
    e.preventDefault();
    const n = amount.trim() ? parseUGX(amount) : null;
    if (amount.trim() && n === null) { setMsg("Enter a whole number of shillings, or leave the amount empty to use as much as is owed."); return; }
    setMsg(""); apply.reset();
    const lineIds = chosen ? chosen.lines.filter((l) => l.line_type === "structure" || l.line_type === "ad_hoc").map((l) => l.id) : undefined;
    apply.mutate({ pupil, target_line_ids: lineIds, amount_minor_units: n ?? undefined }, {
      onSuccess: (r) => { setAmount(""); setBill(""); setMsg(`Applied ${formatUGX((r as { applied_minor_units: number }).applied_minor_units)} of credit.`); },
    });
  }
  return (
    <form onSubmit={submit} className="mt-5 pt-5 border-t border-ink/10 grid grid-cols-1 md:grid-cols-4 gap-4 items-end" aria-label="Apply credit">
      <div className="md:col-span-4">
        <h3 className="font-semibold text-ink">Apply credit</h3>
        <p className="text-xs text-ink/60">This pupil has {formatUGX(credit)} paid beyond what was owed. Spend it on a bill below, or on the oldest bills first.</p>
      </div>
      <div className="md:col-span-2">
        <SelectField label="Apply to" id="credit-bill" value={bill} onChange={setBill} placeholder="Oldest bills first"
          options={open.map((i) => ({ value: i.id, label: `${termName.get(i.term) ?? "Bill"} — ${formatUGX(i.balance_minor_units)} owed` }))} />
      </div>
      <TextField label="Amount (optional)" id="credit-amount" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="All that is owed" />
      <Button type="submit" disabled={apply.isPending || open.length === 0}>{apply.isPending ? "Applying…" : "Apply credit"}</Button>
      {open.length === 0 && !invoices.isFetching && <p className="md:col-span-4 text-xs text-ink/50">Nothing is owed right now. The credit stays on the account for the next bill.</p>}
      {(msg || apply.error) && <p role={apply.error ? "alert" : "status"} className={`md:col-span-4 text-sm ${apply.error ? "text-stamp" : "text-chalkboard-light"}`}>{apply.error ? errorMessage(apply.error) : msg}</p>}
    </form>
  );
}

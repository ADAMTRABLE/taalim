import { useState } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { PupilPicker } from "../../components/PupilPicker";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { useDecideRefund, usePayRefund, useRefundable, useRefunds, useRequestRefund } from "../../lib/queries/finance";
import { errorMessage } from "../../lib/queries/util";
import { parseUGX } from "../../lib/money";
import { n } from "./Bits";

export function RefundsTab() {
  const role = decodeJwtClaims(useAuthStore((s) => s.tokens)?.access ?? "")?.role;
  const canApprove = role === "school_admin" || role === "head_teacher";
  const canAsk = role !== "head_teacher";
  const [status, setStatus] = useState("");
  const list = useRefunds(status);
  const decide = useDecideRefund();
  const pay = usePayRefund();
  const [acting, setActing] = useState<{ id: string; mode: "decline" | "pay" } | null>(null);
  const [text, setText] = useState("");
  const err = decide.error ?? pay.error;

  return (
    <>
      {canAsk && <RequestForm />}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <SelectField label="Status" id="rf-status" value={status} onChange={setStatus} placeholder="Any status" options={["requested", "approved", "paid", "rejected"].map((s) => ({ value: s, label: s }))} />
      </div>
      {err && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(err)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Pupil</th><th className="px-4 py-3 text-right">Amount</th><th className="px-4 py-3">How</th><th className="px-4 py-3">Reason</th><th className="px-4 py-3">Status</th><th /></tr></thead>
          <tbody className="divide-y divide-ink/5">
            {list.data?.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-3">{r.pupil_name}<div className="font-data text-xs text-ink/50">{r.admission_number}</div></td>
                <td className="px-4 py-3 text-right font-data">{n(r.amount_minor_units)}</td>
                <td className="px-4 py-3">{r.method.replace("_", " ")}{r.payout_reference ? <div className="font-data text-xs text-ink/50">{r.payout_reference}</div> : null}</td>
                <td className="px-4 py-3">{r.reason}{r.decision_note ? <div className="text-xs text-ink/50">{r.decision_note}</div> : null}</td>
                <td className="px-4 py-3">{r.status_label}</td>
                <td className="px-4 py-3 text-right whitespace-nowrap">
                  {acting?.id === r.id ? (
                    <form className="flex gap-2 justify-end" onSubmit={(e) => {
                      e.preventDefault();
                      const done = { onSuccess: () => setActing(null) };
                      if (acting.mode === "decline") decide.mutate({ id: r.id, approve: false, note: text }, done); else pay.mutate({ id: r.id, reference: text }, done);
                    }}>
                      <input aria-label={acting.mode === "decline" ? "Reason" : "Reference"} required={acting.mode === "decline"} value={text} onChange={(e) => setText(e.target.value)} placeholder={acting.mode === "decline" ? "Reason" : r.method === "cash" ? "Reference (optional)" : "Transfer reference"} className="border border-ink/20 rounded-sm px-2 py-1 text-xs" />
                      <button className="text-xs text-chalkboard underline" type="submit">Confirm</button>
                      <button className="text-xs underline" type="button" onClick={() => setActing(null)}>Cancel</button>
                    </form>
                  ) : (
                    <>
                      {r.status === "requested" && canApprove && (
                        <>
                          <button className="text-xs text-chalkboard underline mr-3" onClick={() => decide.mutate({ id: r.id, approve: true, note: "" })}>Approve</button>
                          <button className="text-xs text-stamp underline" onClick={() => { setActing({ id: r.id, mode: "decline" }); setText(""); }}>Decline</button>
                        </>
                      )}
                      {r.status === "approved" && canAsk && <button className="text-xs text-chalkboard underline" onClick={() => { setActing({ id: r.id, mode: "pay" }); setText(""); }}>Mark as paid out</button>}
                    </>
                  )}
                </td>
              </tr>
            ))}
            {list.data?.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-ink/50">No refunds yet.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function RequestForm() {
  const [pupil, setPupil] = useState("");
  const [payment, setPayment] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  const [reason, setReason] = useState("");
  const options = useRefundable(pupil);
  const request = useRequestRefund();
  const chosen = options.data?.find((p) => p.id === payment);
  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg mb-1">Refund unspent credit</h2>
      <p className="text-sm text-ink/60 mb-4">Only money that has not been used on fees can go back to the parent. Someone else approves it before any cash leaves.</p>
      <form className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end" onSubmit={(e) => {
        e.preventDefault();
        const a = parseUGX(amount);
        if (a) request.mutate({ payment, amount_minor_units: a, method, reason }, { onSuccess: () => { setAmount(""); setReason(""); setPayment(""); } });
      }}>
        <div className="col-span-2"><PupilPicker id="rf-pupil" value={pupil} onChange={(v) => { setPupil(v); setPayment(""); }} /></div>
        <SelectField label="Payment" id="rf-payment" value={payment} onChange={setPayment} placeholder={pupil ? (options.data?.length === 0 ? "No unspent credit" : "Choose…") : "Pick a pupil first"} required
          options={(options.data ?? []).map((p) => ({ value: p.id, label: `${p.receipt || "payment"} · ${p.method.replace("_", " ")} · UGX ${n(p.refundable)} unspent` }))} />
        <TextField label={chosen ? `Amount (max ${n(chosen.refundable)})` : "Amount (UGX)"} id="rf-amount" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        <SelectField label="Pay back by" id="rf-method" value={method} onChange={setMethod} options={[{ value: "cash", label: "Cash" }, { value: "bank", label: "Bank" }, { value: "mobile_money", label: "Mobile money" }]} />
        <div className="col-span-2"><TextField label="Reason" id="rf-reason" value={reason} onChange={(e) => setReason(e.target.value)} required /></div>
        <div className="col-span-2 md:col-span-4"><Button type="submit" disabled={request.isPending || !payment}>{request.isPending ? "Sending…" : "Send for approval"}</Button></div>
      </form>
      {request.error && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(request.error)}</p>}
    </Card>
  );
}

import { useState } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { useCashHistory, useCloseDay, useDaySummary, useReopenDay } from "../../lib/queries/finance";
import { errorMessage } from "../../lib/queries/util";
import { parseUGX } from "../../lib/money";
import { Exports, Stat, n, today } from "./Bits";

export function CashUpTab() {
  const role = decodeJwtClaims(useAuthStore((s) => s.tokens)?.access ?? "")?.role;
  const canReopen = role === "school_admin" || role === "head_teacher";
  const canClose = role !== "head_teacher";
  const [date, setDate] = useState(today());
  const q = useDaySummary(date);
  const hist = useCashHistory();
  const close = useCloseDay();
  const reopen = useReopenDay();
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const [why, setWhy] = useState("");
  const s = q.data;
  const closed = s?.closed?.is_closed;
  const countedNum = counted === "0" ? 0 : parseUGX(counted);
  const variance = s && countedNum !== null ? countedNum - s.expected_cash : null;

  return (
    <>
      <div className="flex flex-wrap items-end gap-4 mb-4">
        <TextField label="Day" id="cu-date" type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} />
        {s && <Exports path="/api/v1/finance/cash-up/" query={{ date }} name={`cash-up-${date}`} />}
      </div>
      {s && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
            <Stat label="Received" value={`UGX ${n(s.total_received)}`} />
            <Stat label="Cash" value={`UGX ${n(s.by_method.cash?.total)}`} />
            <Stat label="Mobile money" value={`UGX ${n(s.by_method.mobile_money?.total)}`} />
            <Stat label="Bank" value={`UGX ${n(s.by_method.bank?.total)}`} />
          </div>
          <Card className="mb-4">
            <h2 className="font-display text-lg mb-2">Cash in the drawer</h2>
            <p className="text-sm text-ink/70 mb-3">
              Expected <strong className="font-data">UGX {n(s.expected_cash)}</strong>
              {s.cash_refunded_out > 0 && <> (after UGX {n(s.cash_refunded_out)} refunded)</>}
              {s.cash_reversed_out > 0 && <> (after UGX {n(s.cash_reversed_out)} returned for reversed payments)</>}.
            </p>
            {closed && s.closed ? (
              <div role="status" data-testid="closed" className="text-sm">
                <p>Closed by {s.closed.closed_by}: counted <strong className="font-data">UGX {n(s.closed.counted_cash)}</strong>, variance <strong className={`font-data ${s.closed.variance === 0 ? "text-chalkboard" : "text-stamp"}`}>{n(s.closed.variance)}</strong>.{s.closed.note ? ` “${s.closed.note}”` : ""}</p>
                {s.closed.changed_since_close && <p className="text-stamp mt-1">A payment was changed after this day was closed. The system now expects UGX {n(s.expected_cash)}; reopen the day to recount.</p>}
                {canReopen && (
                  <form className="flex gap-2 mt-3 items-end" onSubmit={(e) => { e.preventDefault(); reopen.mutate({ date, reason: why }, { onSuccess: () => setWhy("") }); }}>
                    <TextField label="Reason to reopen" id="cu-why" value={why} onChange={(e) => setWhy(e.target.value)} required />
                    <Button variant="secondary" type="submit" disabled={reopen.isPending}>Reopen day</Button>
                  </form>
                )}
                {reopen.error && <p role="alert" className="text-stamp text-sm mt-2">{errorMessage(reopen.error)}</p>}
              </div>
            ) : canClose ? (
              <form className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end" onSubmit={(e) => { e.preventDefault(); if (countedNum !== null) close.mutate({ date, counted_cash: countedNum, note }, { onSuccess: () => { setCounted(""); setNote(""); } }); }}>
                <TextField label="Cash counted (UGX)" id="cu-counted" value={counted} onChange={(e) => setCounted(e.target.value)} required />
                <div className="text-sm pb-2">{variance !== null && <>Difference: <strong className={`font-data ${variance === 0 ? "text-chalkboard" : "text-stamp"}`}>{variance > 0 ? "+" : ""}{n(variance)}</strong></>}</div>
                <div className="col-span-2"><TextField label={variance ? "Why is it different? (required)" : "Note (optional)"} id="cu-note" value={note} onChange={(e) => setNote(e.target.value)} required={!!variance} /></div>
                <div className="col-span-2 md:col-span-4"><Button type="submit" disabled={close.isPending || countedNum === null}>{close.isPending ? "Closing…" : "Close the day"}</Button></div>
              </form>
            ) : <p className="text-sm text-ink/60">This day is not closed yet.</p>}
            {close.error && <p role="alert" className="text-stamp text-sm mt-2">{errorMessage(close.error)}</p>}
          </Card>
          <Card className="p-0 overflow-hidden mb-6">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Time</th><th className="px-4 py-3">Receipt</th><th className="px-4 py-3">Pupil</th><th className="px-4 py-3">Method</th><th className="px-4 py-3 text-right">Amount</th><th className="px-4 py-3">Cashier</th></tr></thead>
              <tbody className="divide-y divide-ink/5">
                {s.rows.map((r, i) => (
                  <tr key={i}><td className="px-4 py-2 font-data">{r.time}</td><td className="px-4 py-2 font-data">{r.receipt}</td><td className="px-4 py-2">{r.pupil}</td><td className="px-4 py-2">{r.method.replace("_", " ")}</td><td className="px-4 py-2 text-right font-data">{n(r.amount)}</td><td className="px-4 py-2">{r.cashier}</td></tr>
                ))}
                {s.rows.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-ink/50">No payments on this day.</td></tr>}
              </tbody>
            </table>
          </Card>
        </>
      )}
      <h2 className="font-display text-lg mb-2">Recent closes</h2>
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10"><th className="px-4 py-3">Day</th><th className="px-4 py-3 text-right">Expected</th><th className="px-4 py-3 text-right">Counted</th><th className="px-4 py-3 text-right">Variance</th><th className="px-4 py-3">Status</th></tr></thead>
          <tbody className="divide-y divide-ink/5">
            {hist.data?.map((h) => <tr key={h.date}><td className="px-4 py-2 font-data">{h.date}</td><td className="px-4 py-2 text-right font-data">{n(h.expected_cash)}</td><td className="px-4 py-2 text-right font-data">{n(h.counted_cash)}</td><td className={`px-4 py-2 text-right font-data ${h.variance ? "text-stamp" : ""}`}>{n(h.variance)}</td><td className="px-4 py-2">{h.is_closed ? "Closed" : "Reopened"}</td></tr>)}
            {hist.data?.length === 0 && <tr><td colSpan={5} className="px-4 py-6 text-ink/50">No days closed yet.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

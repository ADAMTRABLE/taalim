import { useState, type FormEvent } from "react";
import { api, messageFrom } from "../lib/api";
import { clearCache, useCached, useOnline } from "../lib/cache";
import { fetchChild } from "../lib/queries";
import { go } from "../lib/router";
import { ugx } from "../lib/format";
import { Screen, TopBar } from "../components";

export default function PayScreen({ pupilId }: { pupilId: string }) {
  const q = useCached(`child.${pupilId}`, () => fetchChild(pupilId));
  const online = useOnline();
  const [amount, setAmount] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<number | null>(null);

  const c = q.data;
  const owed = c?.fees.balance ?? 0;
  const value = Number((amount || String(owed)).replace(/[^\d]/g, ""));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const { data, error: err } = await api.POST("/api/v1/parent/children/{pupil_id}/pay/", {
      params: { path: { pupil_id: pupilId } },
      body: { amount: value },
    });
    setBusy(false);
    if (err || !data) return setError(messageFrom(err));
    clearCache(`child.${pupilId}`);
    setDone(data.amount);
  }

  return (
    <>
      <TopBar title="Pay school fees" back={`/child/${pupilId}`} />
      <Screen>
        {!c && <div className="skeleton" />}
        {c && done === null && (
          <form onSubmit={submit}>
            <div className="card"><p className="muted" style={{ margin: 0 }}>{c.full_name} currently owes</p><p className="big owe" style={{ margin: 0 }}>{ugx(owed)}</p></div>
            <label htmlFor="amt">Amount to pay (UGX)</label>
            <input id="amt" inputMode="numeric" value={amount} placeholder={String(owed)} onChange={(e) => setAmount(e.target.value)} />
            <p className="muted">Leave blank to pay everything owed. You can pay part of it. You cannot pay more than is owed.</p>
            {error && <div className="err" role="alert">{error}</div>}
            {!online && <div className="err">You are offline. Connect to the internet to pay.</div>}
            <button className="btn" disabled={busy || !online || value < 1 || value > owed}>{busy ? "Sending…" : `Pay ${ugx(value || 0)}`}</button>
          </form>
        )}
        {done !== null && (
          <>
            <div className="card">
              <h2>Request recorded</h2>
              <p>We recorded your request to pay <strong>{ugx(done)}</strong>.</p>
              <p className="note">Mobile-money checkout is not switched on at this school yet, so <strong>no money has been taken</strong> and your balance has not changed. The school will confirm once payment is received. You can also pay at the school office.</p>
            </div>
            <button className="btn" onClick={() => go(`/child/${pupilId}`)}>Back to {c?.full_name}</button>
          </>
        )}
      </Screen>
    </>
  );
}

import { useEffect, useState, type FormEvent } from "react";
import { api, messageFrom } from "../lib/api";
import { session } from "../lib/session";
import { fetchMe, requestPhoneChange, saveEmail, type ParentMe } from "../lib/queries";
import { Screen, TopBar } from "../components";

export default function SettingsScreen({ forced = false, onChanged }: { forced?: boolean; onChanged?: () => void }) {
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    const { error } = await api.POST("/api/v1/parent/change-password/", { body: { current_password: cur, new_password: next } });
    setBusy(false);
    if (error) return setMsg({ ok: false, text: messageFrom(error) });
    setCur("");
    setNext("");
    setMsg({ ok: true, text: "Password changed." });
    onChanged?.();
  }

  return (
    <>
      <TopBar title={forced ? "Choose your own password" : "Account"} back={forced ? undefined : "/"} />
      <Screen>
        {forced && <p className="note">The school gave you a temporary password. Choose your own now to continue. Type the temporary password below as the current password.</p>}
        {!forced && <Details />}
        <form onSubmit={submit} className="card">
          <h2>Change password</h2>
          <label htmlFor="cur">Current password</label>
          <input id="cur" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} />
          <label htmlFor="new">New password</label>
          <input id="new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
          <p className="muted">At least 8 letters or numbers, not a common password.</p>
          {msg && <div className={msg.ok ? "note" : "err"} role="alert">{msg.text}</div>}
          <button className="btn" disabled={busy || !cur || !next}>Change password</button>
        </form>
        <button className="btn alt" onClick={() => session.signOut()}>Sign out and clear this phone</button>
      </Screen>
    </>
  );
}

function Details() {
  const [me, setMe] = useState<ParentMe | null>(null);
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { fetchMe().then((m) => { setMe(m); setEmail(m.email ?? ""); }).catch(() => undefined); }, []);
  if (!me) return null;

  async function run(fn: () => Promise<ParentMe>, ok: string) {
    setBusy(true); setMsg(null);
    try { const m = await fn(); setMe(m); setPhone(""); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  }

  return (
    <div className="card">
      <h2>My details</h2>
      <p style={{ margin: "0 0 8px" }}><strong>{me.full_name}</strong><br /><span className="muted">Sign-in number: {me.phone}</span></p>
      <form onSubmit={(e) => { e.preventDefault(); run(() => saveEmail(email), "Email saved."); }}>
        <label htmlFor="em">Email (optional)</label>
        <input id="em" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        <button className="btn alt" disabled={busy || email === (me.email ?? "")}>Save email</button>
      </form>
      <form onSubmit={(e) => { e.preventDefault(); run(() => requestPhoneChange(phone), "Request sent. The school will confirm and then you sign in with the new number."); }} style={{ marginTop: 14 }}>
        <label htmlFor="ph">Change my phone number</label>
        <input id="ph" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="New number" disabled={!!me.pending_phone_change} />
        {me.pending_phone_change ? <p className="note" style={{ marginTop: 8 }}>Waiting for the school to confirm {me.pending_phone_change}. Until then, keep using your current number.</p>
          : <><p className="muted">Your number is your sign-in name, so the school checks the change first.</p><button className="btn alt" disabled={busy || phone.trim().length < 9}>Ask the school to change it</button></>}
      </form>
      {msg && <div className={msg.ok ? "note" : "err"} role="alert" style={{ marginTop: 10 }}>{msg.text}</div>}
    </div>
  );
}

import { useState, type FormEvent } from "react";
import { signIn } from "../lib/api";
import { forgotPassword } from "../lib/queries";

const LAST_SCHOOL = "sms.parent.lastSchool";

export function LoginScreen() {
  const [school, setSchool] = useState(() => {
    try { return localStorage.getItem(LAST_SCHOOL) ?? ""; } catch { return ""; }
  });
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [keep, setKeep] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [sent, setSent] = useState<string | null>(null);

  async function sendForgot(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { setSent(await forgotPassword(school, phone)); } catch (err) { setError(navigator.onLine ? (err as Error).message : "You are offline. Connect to the internet and try again."); } finally { setBusy(false); }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(school, phone, password, keep);
      try { localStorage.setItem(LAST_SCHOOL, school.trim().toLowerCase()); } catch { /* ignore */ }
    } catch (err) {
      setError(navigator.onLine ? (err as { detail?: string }).detail ?? "Could not sign in." : "You are offline. Connect to the internet to sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="bar"><h1>School Parent Portal</h1></header>
      <main className="wrap">
        {forgot ? (
          <form onSubmit={sendForgot} noValidate>
            <h2 style={{ margin: "8px 0" }}>Forgot your password?</h2>
            <p className="muted">Enter your school code and phone number. The school will give you a temporary password, which you then change to your own.</p>
            <label htmlFor="fschool">School code</label>
            <input id="fschool" value={school} onChange={(e) => setSchool(e.target.value)} autoCapitalize="none" autoCorrect="off" required />
            <label htmlFor="fphone">Phone number</label>
            <input id="fphone" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" required />
            {sent && <div className="note" role="status">{sent}</div>}
            {error && <div className="err" role="alert">{error}</div>}
            <button className="btn" disabled={busy || !school || !phone || !!sent}>{busy ? "Sending…" : "Ask the school to reset it"}</button>
            <button type="button" className="link" style={{ marginTop: 12 }} onClick={() => { setForgot(false); setSent(null); setError(null); }}>Back to sign in</button>
          </form>
        ) : (
        <form onSubmit={submit} noValidate>
          <h2 style={{ margin: "8px 0" }}>Sign in</h2>
          <p className="muted">Use the phone number the school has for you. The school gives you the password and school code.</p>
          <label htmlFor="school">School code</label>
          <input id="school" value={school} onChange={(e) => setSchool(e.target.value)} autoCapitalize="none" autoCorrect="off" required />
          <label htmlFor="phone">Phone number</label>
          <input id="phone" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" autoComplete="username" required />
          <label htmlFor="pw">Password</label>
          <input id="pw" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          <label className="check">
            <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            <span>Keep me signed in on this phone<br /><span className="muted">Only tick this on your own phone. It lets you read saved information without internet.</span></span>
          </label>
          {error && <div className="err" role="alert">{error}</div>}
          <button className="btn" disabled={busy || !school || !phone || !password}>{busy ? "Signing in…" : "Sign in"}</button>
          <button type="button" className="link" style={{ marginTop: 12 }} onClick={() => { setForgot(true); setError(null); }}>Forgot your password?</button>
        </form>
        )}
      </main>
    </>
  );
}

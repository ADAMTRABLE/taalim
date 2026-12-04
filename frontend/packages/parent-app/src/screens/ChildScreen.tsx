import { downloadReceipt, downloadReportCard, downloadStatement } from "../lib/pdf";
import { useState } from "react";
import { useCached, useOnline } from "../lib/cache";
import { fetchChild, fetchFeedback, fetchHomework, saveEmergency, sendFeedback, type ChildDetail } from "../lib/queries";
import { go } from "../lib/router";
import { DAYS, longDate, ugx } from "../lib/format";
import { Freshness, Pill, Screen, TopBar } from "../components";

const TABS = ["Overview", "Attendance", "Fees", "Results", "Homework", "Timetable", "Contacts"] as const;
type Tab = (typeof TABS)[number];

export function ChildScreen({ pupilId }: { pupilId: string }) {
  const q = useCached(`child.${pupilId}`, () => fetchChild(pupilId));
  const [tab, setTab] = useState<Tab>("Overview");
  const c = q.data;

  return (
    <>
      <TopBar title={c?.full_name ?? "Child"} back="/" />
      <Screen>
        <Freshness updatedAt={q.updatedAt} refreshing={q.refreshing} error={q.error} />
        {q.loading && <><div className="skeleton" /><div className="skeleton" /></>}
        {!c && q.error && <div className="err" role="alert">{q.error} <button className="link" onClick={q.reload}>Try again</button></div>}
        {c && (
          <>
            <div role="tablist" className="tabs">
              {TABS.map((t) => (
                <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>
              ))}
            </div>
            {tab === "Overview" && <Overview c={c} />}
            {tab === "Attendance" && <><Attendance c={c} /><CommentBox id={c.id} topic="attendance" /></>}
            {tab === "Fees" && <><Fees c={c} /><CommentBox id={c.id} topic="fees" /></>}
            {tab === "Results" && <><Results c={c} /><CommentBox id={c.id} topic="marks" /></>}
            {tab === "Homework" && <Homework id={c.id} />}
            {tab === "Timetable" && <Timetable c={c} />}
            {tab === "Contacts" && <Contacts c={c} onSaved={q.reload} />}
          </>
        )}
      </Screen>
    </>
  );
}

function Overview({ c }: { c: ChildDetail }) {
  const a = c.attendance;
  return (
    <>
      <div className="card">
        <p className="muted" style={{ margin: 0 }}>{c.class_name || "Not in a class yet"} · Admission no. {c.admission_number}</p>
      </div>
      <div className="card">
        <p className="muted" style={{ margin: 0 }}>Fees owed</p>
        <p className={`big ${c.fees.balance > 0 ? "owe" : "ok"}`} style={{ margin: "2px 0" }}>{ugx(c.fees.balance)}</p>
        {c.fees.credit > 0 && <p className="note" style={{ margin: "4px 0" }}>Credit on account: <strong>{ugx(c.fees.credit)}</strong>. The school can apply it to any of this child’s bills.</p>}
        {c.can_pay && c.fees.balance > 0 && <PayButton id={c.id} />}
      </div>
      <div className="card">
        <p className="muted" style={{ margin: 0 }}>Attendance{a.term_name ? ` — ${a.term_name}` : ""}</p>
        {a.percent_present === null ? <p style={{ margin: "4px 0" }}>No days marked yet.</p> : (
          <>
            <p className="big" style={{ margin: "2px 0" }}>{a.percent_present}%</p>
            <div className="meter" aria-hidden><i style={{ width: `${a.percent_present}%` }} /></div>
            <p className="muted" style={{ margin: 0 }}>Present {a.counts.present} of {a.days_marked} days</p>
          </>
        )}
      </div>
      {c.results[0] && (
        <div className="card">
          <p className="muted" style={{ margin: 0 }}>Latest report — {c.results[0].term_name}</p>
          <p style={{ margin: "4px 0" }}>{c.results[0].subjects.length} subjects. See the Results tab.</p>
        </div>
      )}
    </>
  );
}

function PayButton({ id }: { id: string }) {
  const online = useOnline();
  return (
    <>
      <button className="btn" disabled={!online} onClick={() => go(`/child/${id}/pay`)} style={{ marginTop: 10 }}>Pay with mobile money</button>
      {!online && <p className="muted">Connect to the internet to make a payment.</p>}
    </>
  );
}

function Attendance({ c }: { c: ChildDetail }) {
  const a = c.attendance;
  return (
    <div className="card">
      <h3>Last 30 days</h3>
      {a.recent.length === 0 && <p className="muted">Nothing marked in the last 30 days.</p>}
      <table>
        <tbody>
          {a.recent.map((d) => (
            <tr key={d.date}><td>{longDate(d.date)}</td><td className="n"><Pill value={d.status} /></td></tr>
          ))}
        </tbody>
      </table>
      <p className="muted">Late days are shown separately and not counted as present, the same as school reports.</p>
    </div>
  );
}

/** A small "download PDF" button with its own busy and error state. Needs the internet, so it is disabled offline. */
function PdfButton({ label, run, ariaLabel }: { label: string; run: () => Promise<void>; ariaLabel: string }) {
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <>
      <button className="link" aria-label={ariaLabel} disabled={!online || busy} onClick={async () => { setBusy(true); setErr(""); try { await run(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }}>
        {busy ? "Preparing…" : label}
      </button>
      {err && <span role="alert" className="err" style={{ display: "block" }}>{err}</span>}
    </>
  );
}

function Fees({ c }: { c: ChildDetail }) {
  return (
    <>
      {!c.can_pay && <p className="note">Your account can view fees but not pay online. Please pay at the school office.</p>}
      {c.fees.invoices.length === 0 && <p className="muted">No fees have been billed yet.</p>}
      {c.fees.invoices.map((inv) => (
        <div className="card" key={inv.id}>
          <div className="row"><h3>{inv.term_name}</h3><Pill value={inv.status} /></div>
          <table>
            <tbody>
              {inv.lines.map((l, i) => <tr key={i}><td>{l.description}</td><td className="n">{ugx(l.amount)}</td></tr>)}
              <tr><td><strong>Total</strong></td><td className="n"><strong>{ugx(inv.total)}</strong></td></tr>
              <tr><td>Paid</td><td className="n">{ugx(inv.paid)}</td></tr>
              <tr><td><strong>Balance</strong></td><td className={`n ${inv.balance > 0 ? "owe" : "ok"}`}><strong>{ugx(inv.balance)}</strong></td></tr>
            </tbody>
          </table>
        </div>
      ))}
      {c.can_pay && c.fees.balance > 0 && <PayButton id={c.id} />}
      <p style={{ margin: "10px 0" }}><PdfButton label="Download fee statement (PDF)" ariaLabel={`Download the fee statement for ${c.full_name} as PDF`} run={() => downloadStatement(c.id, c.full_name)} /></p>
      {c.fees.payments.length > 0 && (
        <div className="card" style={{ marginTop: 12 }}>
          <h3>Payments</h3>
          <table>
            <thead><tr><th>Date</th><th>Status</th><th className="n">Amount</th></tr></thead>
            <tbody>
              {c.fees.payments.map((p) => (
                <tr key={p.id}>
                  <td>{longDate(p.paid_at ?? p.created_at)}{p.receipt_number && <><br /><span className="muted">Receipt {p.receipt_number}</span> · <PdfButton label="PDF" ariaLabel={`Download receipt ${p.receipt_number} as PDF`} run={() => downloadReceipt(c.id, p.id, p.receipt_number)} /></>}</td>
                  <td><Pill value={p.status} /></td>
                  <td className="n">{ugx(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {c.fees.payments.some((p) => p.status === "pending") && <p className="muted">Pending = the school has not yet confirmed receiving the money. A pending payment does not reduce what you owe.</p>}
        </div>
      )}
    </>
  );
}

function Results({ c }: { c: ChildDetail }) {
  if (c.results.length === 0) return <p className="muted">No report has been published yet. You will see marks here once the school releases them.</p>;
  return (
    <>
      {c.results.map((t) => (
        <div className="card" key={t.term_id}>
          <h3>{t.term_name}</h3>
          <table>
            <thead><tr><th>Subject</th><th className="n">Mark</th><th className="n">Grade</th><th className="n">Position</th></tr></thead>
            <tbody>
              {t.subjects.map((s) => (
                <tr key={s.subject}>
                  <td>{s.subject}</td>
                  <td className="n">{s.final_score ?? "—"}</td>
                  <td className="n">{s.grade || "—"}</td>
                  <td className="n">{s.class_position ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {t.attendance_percent !== null && <p className="muted">Attendance that term: {t.attendance_percent}%</p>}
          {t.conduct && <p style={{ margin: "6px 0" }}><strong>Conduct:</strong> {t.conduct}</p>}
          {t.class_teacher_comment && <p style={{ margin: "6px 0" }}><strong>Class teacher:</strong> {t.class_teacher_comment}</p>}
          {t.head_teacher_comment && <p style={{ margin: "6px 0" }}><strong>Head teacher:</strong> {t.head_teacher_comment}</p>}
          {t.promotion_decision && <p style={{ margin: "6px 0" }}><strong>Next year:</strong> {t.promotion_decision === "promote" ? "Promoted" : t.promotion_decision === "repeat" ? "Repeats the class" : t.promotion_decision}{t.promotion_reason ? ` — ${t.promotion_reason}` : ""}</p>}
          {t.next_term_begins && <p style={{ margin: "6px 0" }}><strong>Next term begins:</strong> {longDate(t.next_term_begins)}</p>}
          <PdfButton label="Download report card (PDF)" ariaLabel={`Download the ${t.term_name} report card as PDF`} run={() => downloadReportCard(c.id, t.term_id, `report-card-${c.full_name.replace(/\s+/g, "-").toLowerCase()}-${t.term_id.slice(0, 6)}.pdf`)} />
        </div>
      ))}
    </>
  );
}

function Timetable({ c }: { c: ChildDetail }) {
  if (c.timetable.length === 0) return <p className="muted">The class timetable has not been set up yet.</p>;
  const days = [...new Set(c.timetable.map((s) => s.day))];
  return (
    <>
      {days.map((d) => (
        <div className="card" key={d}>
          <h3>{DAYS[d]}</h3>
          <table>
            <tbody>
              {c.timetable.filter((s) => s.day === d).map((s) => (
                <tr key={s.period}><td className="muted">{s.start}–{s.end}</td><td>{s.subject}<br /><span className="muted">{s.teacher}{s.room ? ` · ${s.room}` : ""}</span></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </>
  );
}

function Homework({ id }: { id: string }) {
  const q = useCached(`homework.${id}`, () => fetchHomework(id));
  const today = new Date().toLocaleDateString("en-CA");
  if (q.loading) return <div className="skeleton" />;
  if (!q.data) return <div className="err" role="alert">{q.error ?? "Could not load homework."} <button className="link" onClick={q.reload}>Try again</button></div>;
  if (q.data.length === 0) return <p className="muted">No homework has been set.</p>;
  return (
    <>
      <Freshness updatedAt={q.updatedAt} refreshing={q.refreshing} error={q.error} />
      {q.data.map((h) => (
        <div className="card" key={h.id}>
          <div className="row"><h3>{h.title}</h3><span className={h.due_date < today ? "muted" : "owe"} style={{ whiteSpace: "nowrap" }}>{h.due_date < today ? "was due " : "due "}{longDate(h.due_date)}</span></div>
          <p className="muted" style={{ margin: "2px 0" }}>{h.subject}</p>
          {h.description && <p style={{ margin: "6px 0 0", whiteSpace: "pre-wrap" }}>{h.description}</p>}
        </div>
      ))}
    </>
  );
}

function Contacts({ c, onSaved }: { c: ChildDetail; onSaved: () => void }) {
  const online = useOnline();
  const e = c.emergency;
  const [f, setF] = useState<Record<string, string>>({ ...e });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (ev: { target: { value: string } }) => setF((p) => ({ ...p, [k]: ev.target.value }));
  async function save(ev: React.FormEvent) {
    ev.preventDefault(); setBusy(true); setMsg(null);
    try { await saveEmergency(c.id, f); setMsg({ ok: true, text: "Saved. The school can now see these contacts." }); onSaved(); } catch (er) { setMsg({ ok: false, text: (er as Error).message }); } finally { setBusy(false); }
  }
  return (
    <form className="card" onSubmit={save}>
      <h3>Emergency contacts for {c.full_name}</h3>
      <p className="muted">People the school may call if you cannot be reached.</p>
      {[["", "First contact"], ["2", "Second contact"]].map(([n, title]) => (
        <fieldset key={n} style={{ border: 0, padding: 0, margin: "0 0 10px" }} disabled={!c.can_pay}>
          <legend><strong>{title}</strong></legend>
          <label htmlFor={`en${n}`}>Name</label><input id={`en${n}`} value={f[`emergency${n}_name`] ?? ""} onChange={set(`emergency${n}_name`)} />
          <label htmlFor={`ep${n}`}>Phone</label><input id={`ep${n}`} inputMode="tel" value={f[`emergency${n}_phone`] ?? ""} onChange={set(`emergency${n}_phone`)} />
          <label htmlFor={`er${n}`}>Relationship</label><input id={`er${n}`} value={f[`emergency${n}_relationship`] ?? ""} onChange={set(`emergency${n}_relationship`)} />
        </fieldset>
      ))}
      {!c.can_pay && <p className="note">Your account can view but not change details for this child. Please ask the school.</p>}
      {msg && <div className={msg.ok ? "note" : "err"} role="alert">{msg.text}</div>}
      <button className="btn" disabled={busy || !online || !c.can_pay}>{busy ? "Saving…" : "Save contacts"}</button>
    </form>
  );
}

/** Lets a parent write to the school about this child's fees, attendance or marks, and read the reply. */
function CommentBox({ id, topic }: { id: string; topic: "fees" | "attendance" | "marks" }) {
  const q = useCached(`feedback.${id}`, () => fetchFeedback(id));
  const online = useOnline();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [sent, setSent] = useState(false);
  const mine = (q.data ?? []).filter((f) => f.topic === topic);
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <h3 style={{ fontSize: "1rem" }}>Comment or question for the school</h3>
      <label htmlFor={`fb-${topic}`}>Your message</label>
      <textarea id={`fb-${topic}`} rows={3} maxLength={1000} value={text} onChange={(e) => { setText(e.target.value); setSent(false); }} style={{ width: "100%", font: "inherit", padding: 10, border: "1.5px solid #9aa3b5", borderRadius: 8 }} />
      {err && <div className="err" role="alert">{err}</div>}
      {sent && <p className="ok" role="status">Sent. The school will reply here.</p>}
      <button className="btn" style={{ marginTop: 8 }} disabled={!online || busy || text.trim().length < 3}
        onClick={async () => { setBusy(true); setErr(""); try { await sendFeedback(id, topic, text); setText(""); setSent(true); q.reload(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }}>
        {busy ? "Sending…" : "Send to school"}
      </button>
      {mine.map((f) => (
        <div key={f.id} style={{ marginTop: 12, borderTop: "1px solid var(--line)", paddingTop: 8 }}>
          <p style={{ margin: 0 }}>{f.message}</p>
          {f.reply ? <p className="note" style={{ margin: "6px 0 0" }}>School reply: {f.reply}</p> : <p className="muted" style={{ margin: "4px 0 0" }}>Waiting for a reply</p>}
        </div>
      ))}
    </div>
  );
}

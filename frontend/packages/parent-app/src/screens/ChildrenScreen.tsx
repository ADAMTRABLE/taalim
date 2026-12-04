import { useCached } from "../lib/cache";
import { fetchChildren } from "../lib/queries";
import { go } from "../lib/router";
import { ugx } from "../lib/format";
import { Freshness, Screen, TopBar } from "../components";

export function ChildrenScreen() {
  const q = useCached("children", fetchChildren);
  return (
    <>
      <TopBar title="My children" />
      <Screen>
        <Freshness updatedAt={q.updatedAt} refreshing={q.refreshing} error={q.error} />
        {q.loading && <><div className="skeleton" /><div className="skeleton" /></>}
        {!q.data && q.error && <div className="err" role="alert">{q.error} <button className="link" onClick={q.reload}>Try again</button></div>}
        {q.data?.length === 0 && <p>No children are linked to your account yet. Please ask the school office.</p>}
        <div className="cards">
        {q.data?.map((c) => (
          <button key={c.id} className="card" style={{ width: "100%", textAlign: "left", display: "block" }} onClick={() => go(`/child/${c.id}`)}>
            <div className="row"><h2 style={{ fontSize: "1.1rem" }}>{c.full_name}</h2><span className="muted">{c.class_name || "—"}</span></div>
            <div className="row" style={{ marginTop: 6 }}>
              <span className="muted">Admission no. {c.admission_number}</span>
              <strong className={c.outstanding_balance > 0 ? "owe" : "ok"}>
                {c.outstanding_balance > 0 ? `Owes ${ugx(c.outstanding_balance)}` : "Fees up to date"}
              </strong>
            </div>
          </button>
        ))}
        </div>
      </Screen>
    </>
  );
}

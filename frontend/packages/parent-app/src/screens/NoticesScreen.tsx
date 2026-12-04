import { useCached } from "../lib/cache";
import { fetchNotices } from "../lib/queries";
import { longDate } from "../lib/format";
import { Freshness, Screen, TopBar } from "../components";

export default function NoticesScreen() {
  const q = useCached("notices", fetchNotices);
  return (
    <>
      <TopBar title="Notices from school" back="/" />
      <Screen>
        <Freshness updatedAt={q.updatedAt} refreshing={q.refreshing} error={q.error} />
        {q.loading && <><div className="skeleton" /><div className="skeleton" /></>}
        {!q.data && q.error && <div className="err" role="alert">{q.error} <button className="link" onClick={q.reload}>Try again</button></div>}
        {q.data?.length === 0 && <p className="muted">There are no notices right now.</p>}
        {q.data?.map((n) => (
          <article className="card" key={n.id}>
            <div className="row"><h2 style={{ fontSize: "1.05rem" }}>{n.title}</h2><span className="muted" style={{ whiteSpace: "nowrap" }}>{longDate(n.publish_date)}</span></div>
            <p className="muted" style={{ margin: "2px 0 8px" }}>{n.audience}</p>
            <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{n.body}</p>
          </article>
        ))}
      </Screen>
    </>
  );
}

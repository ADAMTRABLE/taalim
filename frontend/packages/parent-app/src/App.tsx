import { lazy, Suspense, useEffect, useState, useSyncExternalStore } from "react";
import { fetchMe } from "./lib/queries";
import { session } from "./lib/session";
import { useRoute, go } from "./lib/router";
import { useOnline } from "./lib/cache";
import { LoginScreen } from "./screens/LoginScreen";
import { ChildrenScreen } from "./screens/ChildrenScreen";
import { ChildScreen } from "./screens/ChildScreen";

// Rarely-used screens load on demand so the first paint stays small.
const PayScreen = lazy(() => import("./screens/PayScreen"));
const NoticesScreen = lazy(() => import("./screens/NoticesScreen"));
const SettingsScreen = lazy(() => import("./screens/SettingsScreen"));

export function App() {
  const info = useSyncExternalStore(session.subscribe, () => session.getInfo());
  const online = useOnline();
  const route = useRoute();
  const [forced, setForced] = useState<boolean | null>(null); // null = not checked yet

  useEffect(() => {
    if (!info) { setForced(null); return; }
    fetchMe().then((m) => setForced(!!m.must_change_password)).catch(() => setForced(false));
  }, [info?.userId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!info) return <LoginScreen />;
  if (forced === null && navigator.onLine) return <div className="wrap"><div className="skeleton" /></div>;
  if (forced) return <Suspense fallback={null}><SettingsScreen forced onChanged={() => setForced(false)} /></Suspense>;

  const parts = route.split("/").filter(Boolean); // ["child", id, "pay"]
  let screen;
  if (parts[0] === "child" && parts[1] && parts[2] === "pay") screen = <PayScreen pupilId={parts[1]} />;
  else if (parts[0] === "child" && parts[1]) screen = <ChildScreen pupilId={parts[1]} />;
  else if (parts[0] === "notices") screen = <NoticesScreen />;
  else if (parts[0] === "settings") screen = <SettingsScreen />;
  else screen = <ChildrenScreen />;

  return (
    <>
      {!online && <div className="offline" role="status">No internet — showing the last information saved on this phone.</div>}
      <Suspense fallback={<div className="wrap"><div className="skeleton" /></div>}>{screen}</Suspense>
      <nav className="wrap" style={{ paddingTop: 0, textAlign: "center" }}>
        <button className="link" onClick={() => go("/")}>My children</button>{"  ·  "}
        <button className="link" onClick={() => go("/notices")}>Notices</button>{"  ·  "}
        <button className="link" onClick={() => go("/settings")}>Account</button>
      </nav>
    </>
  );
}

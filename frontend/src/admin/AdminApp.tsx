import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { BackIcon, ChatIcon, HeadsetIcon, LogoutIcon, OverviewIcon, ReceiptIcon, ShieldIcon } from "../components/Icons";
import { LoginForm } from "./LoginModal";
import { AdminState, adminState, logout } from "./api";
import { Overview } from "./views/Overview";
import { Conversations } from "./views/Conversations";
import { PurchasesView } from "./views/Purchases";
import { SafetyView } from "./views/Safety";
import { Escalations } from "./views/Escalations";

export type View = "overview" | "conversations" | "purchases" | "safety" | "escalations";
/** view, label, icon, short label for the phone tab bar */
const NAV: [View, string, ReactNode, string?][] = [
  ["overview", "Ümumi baxış", <OverviewIcon />], ["conversations", "Söhbətlər", <ChatIcon />], ["purchases", "Alışlar", <ReceiptIcon />],
  ["safety", "Təhlükəsizlik", <ShieldIcon />], ["escalations", "Operatora ötürülənlər", <HeadsetIcon />, "Operator"],
];

/** /admin/<view>[/<session>] — read-only operator panel. */
function parse(path: string): { view: View; sid: string | null } {
  const [, , v, sid] = path.split("/");
  const view = (NAV.find(([k]) => k === v)?.[0] ?? "overview") as View;
  return { view, sid: view === "conversations" && sid ? decodeURIComponent(sid) : null };
}

export function AdminApp({ onBack }: { onBack: () => void }) {
  const [state, setState] = useState<AdminState | "loading">("loading");
  const [route, setRoute] = useState(() => parse(location.pathname));

  useEffect(() => { adminState().then(setState); }, []);
  useEffect(() => {
    const onPop = () => setRoute(parse(location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const mainRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const label = NAV.find(([k]) => k === route.view)?.[1];
    document.title = state === "in" && label ? `${label} · İdarə paneli` : "İdarə paneli";
    // the control that led here is gone (login form, table row): continue from the new heading
    if (state === "in" && document.activeElement === document.body) mainRef.current?.querySelector("h1")?.focus();
  }, [state, route]);

  const go = useCallback((view: View, sid: string | null = null) => {
    const path = `/admin/${view}${sid ? `/${encodeURIComponent(sid)}` : ""}`;
    history.pushState(null, "", path);
    setRoute({ view, sid });
  }, []);
  const onUnauthorized = useCallback(() => setState("out"), []);

  if (state === "loading") return <div className="adm adm--center"><p>Yüklənir…</p></div>;
  if (state === "off") return <div className="adm adm--center"><p>İdarə paneli söndürülüb.</p>
    <button type="button" className="btn adm-btn" onClick={onBack}>Söhbətə qayıt</button></div>;
  if (state === "out") return <div className="adm adm--center"><LoginForm inline onSuccess={() => setState("in")} />
    <button type="button" className="btn btn--small btn--bar" onClick={onBack}><BackIcon />Söhbətə qayıt</button></div>;

  const doLogout = async () => { await logout().catch(() => undefined); setState("out"); };
  const props = { onUnauthorized, go };
  return (
    <div className="adm">
      <header className="topbar adm-bar">
        <button type="button" className="btn btn--small btn--bar btn--compact" onClick={onBack}><BackIcon /><span>Söhbətə qayıt</span></button>
        <p className="adm-bar__title">İdarə paneli</p>
        <button type="button" className="btn btn--small btn--bar" onClick={doLogout}><LogoutIcon />Çıxış</button>
      </header>
      <nav className="adm-nav" aria-label="İdarə paneli">
        <ul>
          {NAV.map(([k, label, icon, short]) => (
            <li key={k}><button type="button" className={`adm-nav__item${route.view === k ? " is-active" : ""}`}
                                aria-current={route.view === k ? "page" : undefined} onClick={() => go(k)}>
              <span className="adm-nav__icon">{icon}</span>
              {short ? <><span className="adm-nav__full">{label}</span><span className="adm-nav__short">{short}</span></> : <span>{label}</span>}
            </button></li>
          ))}
        </ul>
      </nav>
      <main ref={mainRef} className="adm-main">
        {route.view === "overview" && <Overview {...props} />}
        {route.view === "conversations" && <Conversations {...props} sid={route.sid} />}
        {route.view === "purchases" && <PurchasesView {...props} />}
        {route.view === "safety" && <SafetyView {...props} />}
        {route.view === "escalations" && <Escalations {...props} />}
      </main>
    </div>
  );
}

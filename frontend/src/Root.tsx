import { useEffect, useState } from "react";
import { App } from "./App";
import { AdminApp } from "./admin/AdminApp";
import { LoginForm } from "./admin/LoginModal";
import { adminState, type AdminState } from "./admin/api";
import "./admin/admin.css";

const isAdmin = () => location.pathname.startsWith("/admin");

/** Chat at "/", read-only admin panel at "/admin". No router dependency. */
export function Root() {
  const [admin, setAdmin] = useState(isAdmin);
  const [feature, setFeature] = useState<AdminState | null>(null);
  const [loginOpen, setLoginOpen] = useState(false);
  // Mounted on the first visit to "/", then kept (hidden) under the admin panel so the conversation survives.
  const [chatOpened, setChatOpened] = useState(!admin);
  if (!admin && !chatOpened) setChatOpened(true);

  useEffect(() => {
    const onPop = () => setAdmin(isAdmin());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  useEffect(() => { if (!admin) adminState().then(setFeature); }, [admin]);

  const openAdmin = () => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); // the panel places focus itself
    history.pushState(null, "", "/admin"); setLoginOpen(false); setAdmin(true);
  };
  const backToChat = () => { history.pushState(null, "", "/"); setAdmin(false); };

  const onAdmin = feature === "in" ? openAdmin : feature === "out" ? () => setLoginOpen(true) : undefined;
  return (
    <>
      {chatOpened && <div hidden={admin}><App onAdmin={onAdmin} visible={!admin} /></div>}
      {admin && <AdminApp onBack={backToChat} />}
      {loginOpen && !admin && <LoginForm onClose={() => setLoginOpen(false)} onSuccess={openAdmin} />}
    </>
  );
}

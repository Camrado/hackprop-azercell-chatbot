import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getFixtures, getReport, sendMessage, setLang } from "./api/client";
import { AccountPanel } from "./components/AccountPanel";
import { AccountStrip } from "./components/AccountStrip";
import { ChatWindow } from "./components/ChatWindow";
import { FixturePicker } from "./components/FixturePicker";
import { LanguageSelector } from "./components/LanguageSelector";
import { SourceDrawer } from "./components/SourceDrawer";
import { strings, SUPPORTED } from "./i18n";
import { SignalField } from "./components/SignalField";
import { useDialogFocus } from "./useDialogFocus";
import { CloseIcon, InfoIcon, LockIcon, PlusIcon } from "./components/Icons";
import type { Account, ChatMessage, Fixture, Lang, QuoteOutcome, Report, Source } from "./types";

interface Props {
  onAdmin?: () => void;
  visible?: boolean; // false while the admin panel covers the chat; the conversation stays in memory
}

export function App({ onAdmin, visible = true }: Props = {}) {
  const [lang, setLangState] = useState<Lang>("az");
  const t = strings(lang);
  const [fixtures, setFixtures] = useState<Fixture[]>([]);
  const [fixture, setFixture] = useState("split");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [account, setAccount] = useState<Account | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [source, setSource] = useState<Source | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const nextId = useRef(1);
  const panelToggleRef = useRef<HTMLButtonElement>(null);
  const panelCloseRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const adminRef = useRef<HTMLButtonElement>(null);
  const wasHidden = useRef(false);
  // Which conversation is on screen. A reply that started in an earlier one is dropped: its offer and
  // balances belong to another test account. The request is not aborted, because it may be a purchase.
  const chatNo = useRef(0);
  const sending = useRef(false); // locks at once; the `busy` state only locks after the next render

  // phone account sheet; on a wide screen the same panel is a normal column, so it stops being a dialog
  useDialogFocus(panelRef, { open: panelOpen, onClose: () => setPanelOpen(false), initial: panelCloseRef, returnTo: panelToggleRef });
  useEffect(() => {
    if (!panelOpen) return;
    const wide = window.matchMedia?.("(min-width: 720px)");
    const onWide = () => { if (wide?.matches) setPanelOpen(false); };
    wide?.addEventListener("change", onWide);
    return () => wide?.removeEventListener("change", onWide);
  }, [panelOpen]);

  // back from the admin panel: the title is ours again and focus returns to the button that opened it
  useEffect(() => {
    if (!visible) { wasHidden.current = true; return; }
    document.title = t.appTitle;
    if (wasHidden.current) { wasHidden.current = false; adminRef.current?.focus(); }
  }, [visible, t.appTitle]);

  useEffect(() => {
    getFixtures().then(setFixtures).catch((e: unknown) => {
      setNotice(e instanceof ApiError && e.status === 404 ? t.errorPractice : t.errorNetwork);
    });
  }, [t.errorNetwork, t.errorPractice]);

  const newChat = useCallback((name?: string) => {
    chatNo.current++;
    sending.current = false;
    if (name) setFixture(name);
    setBusy(false);
    setSessionId(null); setMessages([]); setAccount(null); setReport(null); setNotice(null);
  }, []);

  const send = useCallback(async (text: string) => {
    if (sending.current) return;
    sending.current = true;
    const chat = chatNo.current;
    setBusy(true); setNotice(null); setReport(null);
    const userId = nextId.current++;
    setMessages((m) => [...m, { id: userId, role: "user", text }]);
    const receiptBefore = account?.last_receipt?.receipt_id ?? null;
    try {
      const r = await sendMessage(text, sessionId ? { sessionId } : { fixture });
      if (chat !== chatNo.current) return;
      setSessionId(r.session_id);
      setAccount(r.account);
      // the offer that was open before this turn is now closed: say what the ACCOUNT shows happened
      const receiptAfter = r.account?.last_receipt?.receipt_id ?? null;
      const outcome: QuoteOutcome = r.account === null ? "unknown"
        : receiptAfter !== null && receiptAfter !== receiptBefore ? "accepted" : "not_charged";
      // a new receipt on an account we had already read = this turn bought something
      const bought = account !== null && outcome === "accepted" && r.account?.last_receipt
        ? { data: r.account.last_receipt, at: Date.now() } : undefined;
      setMessages((m) => [
        ...m.map((x) => (x.quote && !x.outcome ? { ...x, outcome } : x)),
        { id: nextId.current++, role: "assistant", text: r.reply, sources: r.sources, quote: r.quote, latencyMs: r.latency_ms, receipt: bought },
      ]);
    } catch (e: unknown) {
      if (chat !== chatNo.current) return;
      const kind = e instanceof ApiError ? e.kind : "network";
      // the failure is shown on the message itself, with a retry; the banner only for setup problems
      setMessages((m) => m.map((x) => (x.id === userId ? { ...x, failed: true } : x)));
      if (kind === "practice_unavailable") setNotice(t.errorPractice);
      else if (kind === "session_not_found") setNotice(t.errorSession);
    } finally {
      if (chat === chatNo.current) { sending.current = false; setBusy(false); }
    }
  }, [sessionId, fixture, account, t]);

  // Retry = send the same text again as a new turn (safe: a repeated "yes" never buys twice — the
  // engine answers "already done" / "no offer to confirm").
  const retry = useCallback((m: ChatMessage) => {
    setMessages((all) => all.filter((x) => x.id !== m.id));
    void send(m.text);
  }, [send]);

  const loadReport = useCallback(() => {
    if (!sessionId) return;
    const chat = chatNo.current;
    getReport(sessionId).then((r) => { if (chat === chatNo.current) setReport(r); })
      .catch(() => { if (chat === chatNo.current) setNotice(t.errorGeneric); });
  }, [sessionId, t.errorGeneric]);

  const current = fixtures.find((f) => f.name === fixture);
  const welcome = current ? t.welcomeAccount(current.label, current.description) : undefined;

  // The newest assistant offer stays live (buttons only disabled while busy) until the next reply
  // arrives and records its outcome — so no "no longer relevant" flash during the request.
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  const liveOffer = lastAssistant?.quote && !lastAssistant.outcome ? lastAssistant : null;

  const changeLang = (l: Lang) => {
    setLangState(l);
    if (sessionId) setLang(sessionId, l).catch(() => undefined);
  };

  return (
    <div className="app">
      <header className="topbar">
        <h1 className="sr-only">{t.appTitle}</h1>
        {onAdmin && <button ref={adminRef} type="button" className="btn btn--small btn--bar btn--compact admin-btn" onClick={onAdmin}><LockIcon /><span>Admin</span></button>}
        <div className="topbar__tools">
          {fixtures.length > 0 && <FixturePicker fixtures={fixtures} value={fixture} label={t.testAccount} onChange={(n) => newChat(n)} />}
          <button type="button" className="btn btn--small btn--bar btn--compact" onClick={() => newChat()}><PlusIcon /><span>{t.newChat}</span></button>
          {SUPPORTED.length > 1 && <LanguageSelector value={lang} options={SUPPORTED} onChange={changeLang} />}
        </div>
      </header>
      {messages.length > 0 && <AccountStrip ref_={panelToggleRef} account={account} quote={liveOffer?.quote ?? null} lang={lang} open={panelOpen} onOpen={() => setPanelOpen(true)} />}
      {notice && <div className="notice" role="alert"><InfoIcon />{notice}</div>}
      <main className="layout">
        <SignalField active={busy} />
        <ChatWindow visible={visible} welcome={welcome} messages={messages} lang={lang} busy={busy}
                    liveQuoteId={liveOffer?.id ?? null} onSend={send} onOpenSource={setSource}
                    onRetry={retry} />
        {panelOpen && <div className="side-backdrop" onClick={() => setPanelOpen(false)} aria-hidden="true" />}
        <aside className={`side${panelOpen ? " side--open" : ""}`} aria-label={t.account}>
          <div ref={panelRef} role={panelOpen ? "dialog" : undefined} aria-modal={panelOpen || undefined} aria-label={panelOpen ? t.account : undefined}>
          <div className="side__head">
            <h2 className="side__title">{t.account}</h2>
            <button ref={panelCloseRef} type="button" className="icon-btn side__close" aria-label={t.close}
                    onClick={() => setPanelOpen(false)}><CloseIcon /></button>
          </div>
          <AccountPanel account={account} fixture={current} quote={liveOffer?.quote ?? null} lang={lang} report={report} onReport={sessionId ? loadReport : null} />
          </div>
        </aside>
      </main>
      <SourceDrawer source={source} lang={lang} onClose={() => setSource(null)} />
    </div>
  );
}

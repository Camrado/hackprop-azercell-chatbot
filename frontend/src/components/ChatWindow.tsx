import { useEffect, useRef, useState, type FormEvent } from "react";
import type { ChatMessage, Lang, Source } from "../types";
import { strings } from "../i18n";
import { MessageBubble } from "./MessageBubble";
import { PaymentSplitCard } from "./PaymentSplitCard";
import { QuickReplies } from "./QuickReplies";
import { ReceiptDownload } from "./ReceiptDownload";
import { TypingIndicator } from "./TypingIndicator";
import { SendIcon, SimIcon } from "./Icons";

interface Props {
  visible?: boolean; // false while the admin panel covers the chat
  welcome?: string; // active test account, shown on an empty chat
  messages: ChatMessage[];
  lang: Lang;
  busy: boolean;
  liveQuoteId: number | null; // the one offer that can still be answered
  onSend: (text: string) => void;
  onOpenSource: (s: Source) => void;
  onRetry: (m: ChatMessage) => void;
}

export function ChatWindow({ visible = true, welcome, messages, lang, busy, liveQuoteId, onSend, onOpenSource, onRetry }: Props) {
  const t = strings(lang);
  const [draft, setDraft] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const scrolledFor = useRef("");
  useEffect(() => {
    const now = `${messages.length}|${busy}`;
    if (!visible || scrolledFor.current === now) return; // a reply that came while hidden scrolls on return
    scrolledFor.current = now;
    if (messages.length === 0) { if (logRef.current) logRef.current.scrollTop = 0; return; } // the greeting starts at its top
    endRef.current?.scrollIntoView?.({ behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "end" });
  }, [messages.length, busy, visible]);

  // Buttons inside the conversation disappear once used. Focus moves on before that happens, so keyboard
  // users keep their place. On touch it goes to the log: focusing the input would open the keyboard.
  const keepFocus = () => {
    const touch = window.matchMedia?.("(pointer: coarse)").matches;
    (touch ? logRef.current : inputRef.current)?.focus({ preventScroll: true });
  };
  const pick = (text: string) => { onSend(text); keepFocus(); };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    onSend(text);
    setDraft("");
  };

  return (
    <div className={`chat${messages.length > 0 ? " is-active" : ""}`}>
      <div ref={logRef} tabIndex={-1} className="chat__log" role="log" aria-live="polite" aria-label={t.appTitle}>
        {messages.length === 0 && (
          <div className="welcome">
            <h2 className="welcome__title">{t.welcomeTitle}</h2>
            <p className="welcome__text">{t.welcomeText}</p>
            {welcome && <p className="welcome__account"><SimIcon />{welcome}</p>}
            <QuickReplies title={t.quickTitle} items={t.quick} onPick={pick} disabled={busy} />
          </div>
        )}
        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} lang={lang} onOpenSource={onOpenSource} onRetry={busy ? undefined : (x) => { onRetry(x); keepFocus(); }}>
            {m.quote && (
              <PaymentSplitCard quote={m.quote} lang={lang} disabled={busy} resolved={m.id !== liveQuoteId} outcome={m.outcome}
                                onConfirm={() => pick(t.confirmMessage)} onDecline={() => pick(t.declineMessage)} />
            )}
            {m.receipt && <ReceiptDownload receipt={m.receipt.data} at={m.receipt.at} lang={lang} />}
          </MessageBubble>
        ))}
        {busy && <TypingIndicator label={t.typing} />}
        <div ref={endRef} />
      </div>
      <form className="composer" onSubmit={submit}>
        <label htmlFor="composer-input" className="sr-only">{t.placeholder}</label>
        {/* stays editable while a reply is on its way, so focus and typing are never lost; submit waits */}
        <input ref={inputRef} id="composer-input" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t.placeholder}
               maxLength={2000} autoComplete="off" enterKeyHint="send" />
        <button type="submit" className="send" aria-label={t.send} disabled={busy || !draft.trim()}><SendIcon /></button>
      </form>
    </div>
  );
}

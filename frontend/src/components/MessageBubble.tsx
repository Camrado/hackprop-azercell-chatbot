import type { ReactNode } from "react";
import type { ChatMessage, Lang, Source } from "../types";
import { strings } from "../i18n";
import { SourceChips } from "./SourceChips";
import { AlertIcon } from "./Icons";

interface Props {
  message: ChatMessage; lang: Lang; onOpenSource: (s: Source) => void;
  onRetry?: (m: ChatMessage) => void; children?: ReactNode;
}

export function MessageBubble({ message, lang, onOpenSource, onRetry, children }: Props) {
  const t = strings(lang);
  const mine = message.role === "user";
  return (
    <div className={`bubble-row bubble-row--${message.role}`}>
      <div className={`bubble bubble--${message.role}`}>
        <span className="sr-only">{mine ? t.you : t.assistant}: </span>
        <p className="bubble__text">{message.text}</p>
        {!mine && <SourceChips sources={message.sources ?? []} lang={lang} onOpen={onOpenSource} />}
        {!mine && message.latencyMs != null && <span className="bubble__meta">{t.latency(message.latencyMs)}</span>}
      </div>
      {message.failed && (
        <div className="bubble-failed" role="alert">
          <AlertIcon />{t.sendFailed}
          {onRetry && <button type="button" className="link-btn" onClick={() => onRetry(message)}>{t.retry}</button>}
        </div>
      )}
      {children}
    </div>
  );
}

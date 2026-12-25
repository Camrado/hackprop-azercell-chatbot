import { useId } from "react";
import type { Lang, Quote, QuoteOutcome } from "../types";
import { formatAzn } from "../format";
import { strings } from "../i18n";
import { packName } from "../packs";
import { CheckIcon, CloseIcon, InfoIcon, RenewIcon } from "./Icons";

interface Props {
  quote: Quote;
  lang: Lang;
  onConfirm: () => void;
  onDecline: () => void;
  disabled: boolean; // a request is in flight
  resolved: boolean; // the conversation moved on: this offer can no longer be answered here
  outcome?: QuoteOutcome; // when resolved: what the account service shows happened
}

/** The offer as a card: what, how long, how much, and exactly which balance pays what. */
export function PaymentSplitCard({ quote, lang, onConfirm, onDecline, disabled, resolved, outcome }: Props) {
  const t = strings(lang);
  const titleId = useId();
  const mobilePct = quote.price_q > 0 ? Math.round((quote.mobile_q / quote.price_q) * 100) : 0;
  const name = packName(quote.pack_id, `${quote.gb} GB`);
  return (
    <article className={`offer${resolved ? " is-resolved" : ""}${outcome === "accepted" ? " is-accepted" : ""}`}
             aria-labelledby={titleId}>
      <div className="offer__body">
        <header className="offer__head">
          <h2 id={titleId} className="offer__title">{name} · {t.days(quote.days)}</h2>
          <span className="offer__price" data-testid="price">{formatAzn(quote.price_q, lang)}</span>
        </header>
        <div className="split-bar" role="img"
             aria-label={`${t.fromMobile} ${formatAzn(quote.mobile_q, lang)}, ${t.fromWallet} ${formatAzn(quote.wallet_q, lang)}`}>
          {quote.mobile_q > 0 && <span className="split-bar__mobile" style={{ width: `${mobilePct}%` }} />}
          {quote.wallet_q > 0 && <span className="split-bar__wallet" style={{ width: `${100 - mobilePct}%` }} />}
        </div>
        <dl className="offer__rows">
          <div><dt><i className="dot dot--mobile" />{t.fromMobile}</dt><dd data-testid="mobile">{formatAzn(quote.mobile_q, lang)}</dd></div>
          <div><dt><i className="dot dot--wallet" />{t.fromWallet}</dt><dd data-testid="wallet">{formatAzn(quote.wallet_q, lang)}</dd></div>
        </dl>
        <p className="offer__notes"><RenewIcon />{t.autoRenew} · {t.tariffUnchanged}</p>
      </div>
      {resolved ? (
        <p className="offer__outcome">
          {outcome === "accepted" ? <CheckIcon /> : outcome === "not_charged" ? <CloseIcon /> : <InfoIcon />}
          {outcome === "accepted" ? t.offerAccepted : outcome === "not_charged" ? t.offerNotCharged : t.offerResolved}
        </p>
      ) : (
        <div className="offer__actions">
          <button type="button" className="btn btn--pay" onClick={onConfirm} disabled={disabled}>{t.confirm}</button>
          <button type="button" className="btn btn--on-dark" onClick={onDecline} disabled={disabled}>{t.decline}</button>
        </div>
      )}
    </article>
  );
}

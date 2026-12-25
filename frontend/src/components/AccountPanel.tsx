import { useEffect, useRef, useState } from "react";
import type { Account, Fixture, Lang, Quote, Report } from "../types";
import { formatAzn } from "../format";
import { strings } from "../i18n";
import { packName } from "../packs";
import { PackUsageBar } from "./PackUsageBar";
import { RenewIcon, SimIcon } from "./Icons";

interface Props {
  account: Account | null;
  fixture?: Fixture; // the chosen test account, described before the chat starts
  quote: Quote | null; // the open offer: the balances preview what a yes would leave
  lang: Lang;
  report: Report | null;
  onReport: (() => void) | null; // null until a chat exists
}

const COUNT_MS = 700;

/** The number shown while a balance moves from its old to its new value. */
export function useCounted(q: number): number {
  const [shown, setShown] = useState(q);
  const from = useRef(q);
  useEffect(() => {
    const start = from.current;
    if (start === q) return;
    from.current = q;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(q); return; }
    const t0 = performance.now();
    let raf = requestAnimationFrame(function step(now) {
      const p = Math.min(1, Math.max(0, (now - t0) / COUNT_MS));
      setShown(p === 1 ? q : Math.round(start + (q - start) * (1 - (1 - p) ** 4)));
      if (p < 1) raf = requestAnimationFrame(step);
    });
    return () => { cancelAnimationFrame(raf); setShown(q); };
  }, [q]);
  return shown;
}

interface BalanceProps { kind: "mobile" | "wallet"; label: string; q: number; take: number; lang: Lang }

function Balance({ kind, label, q, take, lang }: BalanceProps) {
  const t = strings(lang);
  const shown = useCounted(q);
  return (
    <div className={`balance${take > 0 ? " is-pending" : ""}`}>
      <span className="balance__label"><i className={`dot dot--${kind}`} />{label}</span>
      <span className="balance__value">{formatAzn(shown, lang)}</span>
      {take > 0 && <span className="balance__after">{t.afterConfirm(formatAzn(q - take, lang))}</span>}
    </div>
  );
}

export function AccountPanel({ account, fixture, quote, lang, report, onReport }: Props) {
  const t = strings(lang);
  if (!account) {
    return (
      <div className="panel">
        {fixture && (
          <div className="panel__intro">
            <p className="panel__lead">{fixture.label}</p>
            <p className="panel__muted">{fixture.description}</p>
          </div>
        )}
        <p className="panel__muted">{t.accountEmpty}</p>
      </div>
    );
  }
  const blocked = account.line_status !== "active";
  const r = account.last_receipt;
  return (
    <div className="panel">
      <div>
        <p className="panel__lead">{account.tariff_name || account.tariff}</p>
        <p className="panel__muted">{t.tariff} {account.tariff}</p>
      </div>
      <div className="balances">
        <Balance kind="mobile" label={t.mobileBalance} q={account.mobile_q} take={quote?.mobile_q ?? 0} lang={lang} />
        <Balance kind="wallet" label={t.wallet} q={account.wallet_q} take={quote?.wallet_q ?? 0} lang={lang} />
      </div>
      <dl className="status">
        <div><dt>{t.line}</dt><dd className={blocked ? "is-bad" : "is-ok"}>{blocked ? t.lineBlocked : t.lineActive}</dd></div>
        <div><dt>{t.roaming}</dt><dd className={account.roaming_active ? "is-ok" : undefined}>{account.roaming_active ? t.on : t.off}</dd></div>
      </dl>
      <section>
        <h3 className="panel__h">{t.packs}</h3>
        {account.packs.length === 0 ? <p className="panel__muted">{t.noPacks}</p> : (
          <ul className="packs">
            {account.packs.map((p, i) => (
              <li key={`${p.pack_id}-${i}`} className="pack">
                <div className="pack__top">
                  <b>{packName(p.pack_id)}</b>
                  <span className="pack__renew">{p.auto_renew ? <><RenewIcon />{t.renewOn}</> : t.renewOff}</span>
                </div>
                <PackUsageBar pct={p.used_pct} label={t.used(p.used_pct)} />
                <span className="panel__muted">{t.used(p.used_pct)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {r && (
        <section className="receipt" key={String(r.receipt_id ?? "")}>
          <h3 className="receipt__title">{t.lastReceipt}</h3>
          <p className="receipt__main"><b>{packName(String(r.pack_id ?? ""))}</b><b>{formatAzn(Number(r.price_q ?? 0), lang)}</b></p>
          <p className="receipt__split">{t.paid(formatAzn(Number(r.paid_mobile_q ?? 0), lang), formatAzn(Number(r.paid_wallet_q ?? 0), lang)).replace(/ AZN/g, "\u00a0AZN")}</p>
          <p className="receipt__id">{String(r.receipt_id ?? "")}</p>
        </section>
      )}
      {onReport && (
        <div className="report">
          <button type="button" className="btn btn--small btn--on-dark" onClick={onReport}><SimIcon />{t.report}</button>
          {report && (
            <p className="panel__muted" role="status">
              {t.purchases(report.purchases)} · {t.mobileBalance}: {formatAzn(report.state.mobile_q, lang)} · {t.wallet}: {formatAzn(report.state.wallet_q, lang)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

import type { Ref } from "react";
import type { Account, Lang, Quote } from "../types";
import { formatAzn } from "../format";
import { strings } from "../i18n";
import { useCounted } from "./AccountPanel";
import { ArrowIcon, ChevronIcon } from "./Icons";

interface Props { ref_: Ref<HTMLButtonElement>; account: Account | null; quote: Quote | null; lang: Lang; open: boolean; onOpen: () => void }

/** Phones have no room for the account column, so both balances stay on screen here: what each holds,
 *  what a yes would leave, and the count-down after a purchase. Tapping opens the full account. */
export function AccountStrip({ ref_, account, quote, lang, open, onOpen }: Props) {
  const t = strings(lang);
  return (
    <button ref={ref_} type="button" className="strip" aria-haspopup="dialog" aria-expanded={open} onClick={onOpen}>
      {account ? (
        <>
          <span className="sr-only">{t.account}: </span>
          <Cell kind="mobile" label={t.mobileBalance} q={account.mobile_q} take={quote?.mobile_q ?? 0} lang={lang} />
          <Cell kind="wallet" label={t.wallet} q={account.wallet_q} take={quote?.wallet_q ?? 0} lang={lang} />
        </>
      ) : <span className="strip__title">{t.account}</span>}
      <ChevronIcon />
    </button>
  );
}

function Cell({ kind, label, q, take, lang }: { kind: "mobile" | "wallet"; label: string; q: number; take: number; lang: Lang }) {
  const t = strings(lang);
  const shown = useCounted(q);
  const after = formatAzn(q - take, lang);
  return (
    <span className="strip__cell">
      <span className="strip__label"><i className={`dot dot--${kind}`} />{label}</span>
      <span className="strip__value">
        {take > 0 ? <><span className="strip__now">{formatAzn(shown, lang).replace(" AZN", "")}</span><ArrowIcon /><span className="sr-only">{t.afterConfirm("")}</span>{after}</>
          : formatAzn(shown, lang)}
      </span>
    </span>
  );
}

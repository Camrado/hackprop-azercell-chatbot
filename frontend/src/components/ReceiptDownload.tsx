import { useState } from "react";
import type { Lang, Receipt } from "../types";
import { strings } from "../i18n";
import { downloadReceipt } from "../receipt";
import { DownloadIcon } from "./Icons";

/** Shown under the reply that completed a purchase (the account service returned a new receipt). */
export function ReceiptDownload({ receipt, at, lang }: { receipt: Receipt; at: number; lang: Lang }) {
  const t = strings(lang);
  const [failed, setFailed] = useState(false);
  return (
    <div className="receipt-dl">
      <button type="button" className="btn btn--small btn--soft"
              onClick={() => { setFailed(false); downloadReceipt(receipt, at, lang).catch(() => setFailed(true)); }}>
        <DownloadIcon />{t.receiptDownload}
      </button>
      {failed && <span className="receipt-dl__error" role="alert">{t.receiptFailed}</span>}
    </div>
  );
}

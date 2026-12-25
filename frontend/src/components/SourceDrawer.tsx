import { useCallback, useRef, useState } from "react";
import type { Lang, Source } from "../types";
import { strings } from "../i18n";
import { useDialogFocus } from "../useDialogFocus";
import { CloseIcon } from "./Icons";

interface Props { source: Source | null; lang: Lang; onClose: () => void }

const EXIT_MS = 200; // shorter than the 300 ms enter

/** Knowledge-base section viewer. Focus moves in on open, stays inside, and goes back to the chip on close. */
export function SourceDrawer({ source, lang, onClose }: Props) {
  const t = strings(lang);
  const closeRef = useRef<HTMLButtonElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [closing, setClosing] = useState(false);
  const closingRef = useRef(false); // a second Escape or click during the exit does nothing

  const requestClose = useCallback(() => {
    if (closingRef.current) return;
    closingRef.current = true;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    setClosing(true);
    window.setTimeout(() => { closingRef.current = false; setClosing(false); onClose(); }, reduce ? 0 : EXIT_MS);
  }, [onClose]);

  useDialogFocus(boxRef, { open: source !== null, onClose: requestClose, initial: closeRef });

  if (!source) return null;
  return (
    <div className={`overlay${closing ? " is-closing" : ""}`} onClick={requestClose}>
      <div ref={boxRef} className="drawer" role="dialog" aria-modal="true" aria-labelledby="source-title"
             onClick={(e) => e.stopPropagation()}>
        <div className="drawer__head">
          <span className="chip chip--static">{source.code}</span>
          <button ref={closeRef} type="button" className="icon-btn" aria-label={t.close} onClick={requestClose}>
            <CloseIcon />
          </button>
        </div>
        <h2 id="source-title" className="drawer__title">{source.title}</h2>
        <p className="drawer__text">{source.text}</p>
        {source.page != null && <p className="drawer__meta">{t.sourcePage(source.page)}</p>}
      </div>
    </div>
  );
}

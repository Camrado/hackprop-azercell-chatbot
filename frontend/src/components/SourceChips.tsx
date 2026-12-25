import type { Lang, Source } from "../types";
import { strings } from "../i18n";

interface Props { sources: Source[]; lang: Lang; onOpen: (s: Source) => void }

/** Knowledge-base codes behind the answer; hover shows the title, click opens the full text. */
export function SourceChips({ sources, lang, onOpen }: Props) {
  if (sources.length === 0) return null;
  const t = strings(lang);
  return (
    <div className="chips" role="group" aria-label={t.sources}>
      <span className="chips__label">{t.sources}:</span>
      {sources.map((s) => (
        <button key={s.code} type="button" className="chip" title={s.title}
                aria-label={t.sourceOpen(s.code)} onClick={() => onOpen(s)}>
          {s.code}
        </button>
      ))}
    </div>
  );
}

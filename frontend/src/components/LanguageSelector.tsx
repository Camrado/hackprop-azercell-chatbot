import type { Lang } from "../types";

interface Props { value: Lang; options: Lang[]; onChange: (lang: Lang) => void }

/** Rendered only when more than one language is available. */
export function LanguageSelector({ value, options, onChange }: Props) {
  return (
    <select className="lang" aria-label="Dil / Language" value={value} onChange={(e) => onChange(e.target.value as Lang)}>
      {options.map((l) => <option key={l} value={l}>{l.toUpperCase()}</option>)}
    </select>
  );
}

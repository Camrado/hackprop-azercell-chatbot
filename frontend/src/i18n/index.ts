import type { Lang } from "../types";
import { az, type Strings } from "./az";

// Only Azerbaijani is shipped; en/ru/tr can be added here (same keys, typed by Strings).
const tables: Partial<Record<Lang, Strings>> = { az };
export const SUPPORTED: Lang[] = ["az"];
export function strings(lang: Lang): Strings {
  return tables[lang] ?? az;
}

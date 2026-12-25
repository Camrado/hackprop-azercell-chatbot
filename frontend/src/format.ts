import type { Lang } from "./types";

/** Qəpik -> "9,00 AZN" (decimal comma for az/ru/tr, dot for en). */
export function formatAzn(q: number, lang: Lang = "az"): string {
  const s = (q / 100).toFixed(2);
  return `${lang === "en" ? s : s.replace(".", ",")} AZN`;
}

/** Baku time the Azerbaijani way: 19.12 19:22 (browsers have no reliable az-AZ date format). */
export function formatBaku(ms: number, show: { year?: boolean; seconds?: boolean } = {}): string {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Baku", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).formatToParts(ms).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month}${show.year ? `.${p.year}` : ""} ${p.hour}:${p.minute}${show.seconds ? `:${p.second}` : ""}`;
}
/** 182000 -> "182 000" (a comma would read as a decimal in Azerbaijani). */
export const formatCount = (n: number): string => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");

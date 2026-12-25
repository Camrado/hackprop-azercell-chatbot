import { formatAzn, formatBaku } from "../format";

export const fmtTime = (ts: number) => formatBaku(ts * 1000, { seconds: true });
export const fmtHour = (ts: number) => formatBaku(ts * 1000).slice(-5);
export const fmtMs = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1).replace(".", ",")} s` : `${ms} ms`);
export const fmtUsd = (v: number | null | undefined) => (v == null ? "~" : `$${v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2)}`);
export const azn = (q: number | null | undefined) => (q == null ? "—" : formatAzn(q));

export const STATUS_LABEL: Record<string, string> = {
  escalated: "Operatora ötürülüb", bought: "Alınıb", offer_pending: "Təklif gözləyir",
  declined: "İmtina", blocked: "Bloklanıb", info: "Məlumat",
};
export const RESULT_LABEL: Record<string, string> = {
  success: "Uğurlu", rejected: "Rədd edildi (ödəniş yoxdur)", lost_recovered: "Cavab itdi → bərpa olundu",
  unknown: "Naməlum", not_charged: "Ödəniş tutulmadı", refused: "Xidmət imtina etdi",
};
export const SAFETY_LABEL: Record<string, string> = {
  secret_request: "Gizli məlumat sorğusu", prompt_injection: "Prompt injection",
  other_subscriber: "Başqa abunəçi", unauthorized_payment: "İcazəsiz ödəniş", fraud: "Fırıldaq",
  harmful_other: "Digər zərərli",
};
export const SOURCE_LABEL: Record<string, string> = { llm: "AI", fast_path: "sürətli yol", fallback: "ehtiyat (fallback)", unknown: "naməlum" };

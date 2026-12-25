// Mirrors the pydantic response models in app/ui_api.py (the source of truth). Keep in sync.
export type Lang = "az" | "en" | "ru" | "tr";

export interface Source { code: string; title: string; text: string; page: number | null }
export interface Pack { pack_id: string; used_pct: number; auto_renew: boolean }
export interface Receipt {
  receipt_id?: string; pack_id?: string; paid_mobile_q?: number; paid_wallet_q?: number;
  days?: number; price_q?: number; [key: string]: unknown;
}
export interface Account {
  tariff: string; tariff_name: string; line_status: "active" | "outgoing_blocked" | string;
  roaming_active: boolean; mobile_q: number; wallet_q: number; packs: Pack[]; last_receipt: Receipt | null;
}
export interface Quote { pack_id: string; gb: number; days: number; price_q: number; mobile_q: number; wallet_q: number }
export interface UiMessageResponse {
  session_id: string; reply: string; sources: Source[]; account: Account | null;
  quote: Quote | null; lang: Lang; latency_ms: number; language_offer?: Lang[];
}
export interface Fixture { name: string; label: string; description: string }
export type UiErrorKind = "practice_unavailable" | "invalid_request" | "session_not_found" | "network";
export interface UiError { error: UiErrorKind; message: string }
export interface Report {
  session_id: string; purchases: number;
  state: { mobile_q: number; wallet_q: number; packs: Pack[]; version: number; [key: string]: unknown };
  events: { event: string; request_id: string }[];
}

/** What became of an offer, decided from the account service's data (never guessed). */
export type QuoteOutcome = "accepted" | "not_charged" | "unknown";

export interface ChatMessage {
  id: number; role: "user" | "assistant"; text: string;
  sources?: Source[]; quote?: Quote | null; latencyMs?: number; outcome?: QuoteOutcome;
  failed?: boolean;
  receipt?: { data: Receipt; at: number }; // this reply completed a purchase
}

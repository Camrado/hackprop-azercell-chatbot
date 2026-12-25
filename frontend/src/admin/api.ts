/** Admin panel API. Cookie auth (HttpOnly), read-only. */
export class AdminError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, { credentials: "same-origin", headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new AdminError(0, "network");
  }
  const body: unknown = await resp.json().catch(() => null);
  if (!resp.ok) {
    const err = body as { error?: string } | null;
    throw new AdminError(resp.status, err?.error ?? `HTTP ${resp.status}`);
  }
  return body as T;
}

export type AdminState = "off" | "out" | "in";

/** off = feature disabled (404), out = enabled but not logged in, in = logged in. */
export async function adminState(): Promise<AdminState> {
  try { await req("/admin/api/me"); return "in"; } catch (e) {
    return e instanceof AdminError && e.status === 401 ? "out" : "off";
  }
}
export const login = (username: string, password: string) =>
  req<{ ok: true }>("/admin/api/login", { method: "POST", body: JSON.stringify({ username, password }) });
export const logout = () => req<{ ok: true }>("/admin/api/logout", { method: "POST" });

export type Range = "today" | "24h" | "all";
export interface Overview {
  turns: number; sessions: number; p50_ms: number; p95_ms: number; max_ms: number;
  llm_pct: number; fast_path_pct: number; fallback_pct: number; errors: number; cost_usd: number;
  cost_today_usd: number; cost_unknown_turns: number;
  tokens: { in: number; out: number; cache_read: number };
  model_live: string | null; llm_profile: string | null; commit: string;
  hourly: { hour: number; turns: number; p95_ms: number }[];
  top_intents: [string, number][]; top_sources: [string, number][];
}
export type Status = "escalated" | "bought" | "offer_pending" | "declined" | "blocked" | "info";
export interface SessionRow {
  session_id: string; origin: string; first_ts: number; last_ts: number; turns: number;
  last_user_message: string; status: Status; purchases: number; escalated: boolean;
}
export interface Turn {
  id?: number; ts: number; request_id?: string; origin?: string; user_message: string; reply: string;
  source_ids: string[]; intents?: string[]; decision?: string; understand_source?: string; model?: string | null;
  latency_ms?: number; llm_ms?: number; cost_usd?: number | null; pack_id?: string | null; price_q?: number | null;
  mobile_q?: number | null; wallet_q?: number | null; purchase_result?: string | null; safety?: string[];
  rude?: boolean; escalated?: boolean; support_summary?: string | null; error?: string | null; legacy?: boolean;
}
export interface PurchaseRow {
  ts: number; session_id: string; pack_id: string; price_q: number; mobile_q: number; wallet_q: number; result: string;
}
export interface Purchases {
  rows: PurchaseRow[];
  totals: { success: number; rejected: number; lost_recovered: number; unknown: number; not_charged: number; refused: number; amount_q: number };
  duplicate_payments: number;
}
export interface Safety {
  counts: Record<string, number>; rude: number;
  examples: { ts: number; session_id: string; categories: string[]; user_message: string; reply: string }[];
}
export interface Escalation { ts: number; session_id: string; user_message: string; support_summary: string; decision: string }

export const getOverview = (r: Range) => req<Overview>(`/admin/api/overview?range=${r}`);
export const getSessions = (status = "") =>
  req<{ total: number; counts: Record<string, number>; rows: SessionRow[] }>(`/admin/api/sessions?limit=200&status=${encodeURIComponent(status)}`);
export const getSession = (sid: string) =>
  req<{ session_id: string; status: Status; turns: Turn[] }>(`/admin/api/sessions/${encodeURIComponent(sid)}`);
export const getPurchases = () => req<Purchases>("/admin/api/purchases");
export const getSafety = () => req<Safety>("/admin/api/safety");
export const getEscalations = () => req<{ rows: Escalation[] }>("/admin/api/escalations");

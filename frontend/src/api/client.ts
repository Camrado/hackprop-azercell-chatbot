import type { Fixture, Lang, Report, UiError, UiMessageResponse } from "../types";

export class ApiError extends Error {
  constructor(public readonly kind: UiError["error"], message: string, public readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new ApiError("network", "Serverə qoşulmaq mümkün olmadı.", 0);
  }
  const body: unknown = await resp.json().catch(() => null);
  if (!resp.ok) {
    const err = body as Partial<UiError> | null;
    throw new ApiError(err?.error ?? "invalid_request", err?.message ?? `HTTP ${resp.status}`, resp.status);
  }
  return body as T;
}

const post = <T>(path: string, data: unknown) => request<T>(path, { method: "POST", body: JSON.stringify(data) });

/** First message of a chat carries the fixture, later ones the session_id. */
export function sendMessage(message: string, session: { sessionId: string } | { fixture: string }) {
  const body = "sessionId" in session ? { session_id: session.sessionId, message } : { fixture: session.fixture, message };
  return post<UiMessageResponse>("/ui/message", body);
}
export const getReport = (sessionId: string) => post<Report>("/ui/report", { session_id: sessionId });
export const getFixtures = () => request<Fixture[]>("/ui/fixtures");
export const setLang = (sessionId: string, lang: Lang) => post<{ lang: Lang }>("/ui/lang", { session_id: sessionId, lang });

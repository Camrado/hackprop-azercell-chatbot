import { useCallback, useEffect, useRef, useState } from "react";
import { AlertIcon, ArrowIcon } from "../../components/Icons";
import { AdminError } from "../api";
import { fmtHour } from "../fmt";
import type { View } from "../AdminApp";

export interface ViewProps { onUnauthorized: () => void; go: (v: View, sid?: string | null) => void }

export interface Query<T> { data: T | null; error: string | null; loadedAt: number | null; reload: () => void }

/** Loads data; refreshes every `everyMs` while the tab is visible; 401 → login.
 *  A failed refresh keeps the last data and sets `error`, so the view can say the numbers are old. */
export function useData<T>(load: () => Promise<T>, onUnauthorized: () => void, everyMs = 0, deps: unknown[] = []): Query<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadedAt, setLoadedAt] = useState<number | null>(null);
  const key = JSON.stringify(deps);
  const wanted = useRef(key); // what the view asks for now (filter, range, session)
  const shown = useRef<string | null>(null); // what `data` belongs to
  const started = useRef(0), finished = useRef(0);
  const run = useCallback(() => {
    const n = ++started.current;
    wanted.current = key;
    // late: the filter changed meanwhile, or a newer request has already answered
    const late = () => wanted.current !== key || n < finished.current;
    load().then((d) => {
      if (late()) return;
      finished.current = n; shown.current = key;
      setData(d); setError(null); setLoadedAt(Date.now());
    }).catch((e: unknown) => {
      if (e instanceof AdminError && e.status === 401) { onUnauthorized(); return; }
      if (late()) return;
      finished.current = n;
      if (shown.current !== key) setData(null); // never show one filter's rows under another's name
      setError("Məlumatı yükləmək mümkün olmadı.");
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    run();
    if (!everyMs) return;
    const id = window.setInterval(() => { if (document.visibilityState === "visible") run(); }, everyMs);
    return () => window.clearInterval(id);
  }, [run, everyMs]);
  return { data, error, loadedAt, reload: run };
}

const Retry = ({ onClick }: { onClick: () => void }) =>
  <button type="button" className="link-btn" onClick={onClick}>Yenidən cəhd et</button>;

/** Shown above data that could not be refreshed: the numbers below are from the given time. */
export function Stale({ q }: { q: Query<unknown> }) {
  if (!q.error || q.data === null || q.loadedAt === null) return null;
  return (
    <div className="notice adm-notice" role="status">
      <AlertIcon /><span>Məlumat yenilənmir. Son yenilənmə: {fmtHour(q.loadedAt / 1000)}.</span><Retry onClick={q.reload} />
    </div>
  );
}

export function Head({ title, children }: { title: string; children?: React.ReactNode }) {
  return <header className="adm-head"><h1 tabIndex={-1}>{title}</h1><div className="adm-head__tools">{children}</div></header>;
}

interface TileProps { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "ok" | "bad"; onClick?: () => void }

/** A metric; `hint` sits in the card's footer strip. With onClick the whole tile is a button. */
export function Tile({ label, value, hint, tone, onClick }: TileProps) {
  const cls = `adm-tile${tone ? ` adm-tile--${tone}` : ""}`;
  const body = (
    <>
      <span className="adm-tile__label">{label}{onClick && <ArrowIcon />}</span>
      <span className="adm-tile__value">{value}</span>
      {hint && <span className="adm-tile__hint">{hint}</span>}
    </>
  );
  return onClick ? <button type="button" className={`${cls} adm-tile--link`} onClick={onClick}>{body}</button> : <div className={cls}>{body}</div>;
}

/** One diagnostic of a turn. The name is written out: a tooltip does not exist on a phone. */
export function Fact({ name, bad, children }: { name: string; bad?: boolean; children: React.ReactNode }) {
  return <span className={`adm-fact${bad ? " adm-fact--bad" : ""}`}><span>{name}</span> {children}</span>;
}

export function Pill({ kind, children }: { kind: string; children: React.ReactNode }) {
  return <span className={`adm-pill adm-pill--${kind}`}>{children}</span>;
}

export function State({ error, empty, onRetry }: { error: string | null; empty?: string; onRetry?: () => void }) {
  if (error) return <div className="adm-empty" role="alert">{error} {onRetry && <Retry onClick={onRetry} />}</div>;
  return <p className="adm-empty">{empty ?? "Yüklənir…"}</p>;
}

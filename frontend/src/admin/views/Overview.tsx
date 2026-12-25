import { useState } from "react";
import { getOverview, type Overview as O, type Range } from "../api";
import { formatCount } from "../../format";
import { fmtHour, fmtMs, fmtUsd } from "../fmt";
import { Head, Stale, State, Tile, useData, type ViewProps } from "./common";

const RANGES: [Range, string][] = [["today", "Bu gün"], ["24h", "24 saat"], ["all", "Hamısı"]];

export function Overview({ onUnauthorized, go }: ViewProps) {
  const [range, setRange] = useState<Range>("today");
  const q = useData(() => getOverview(range), onUnauthorized, 10000, [range]);
  const { data, error } = q;
  return (
    <section>
      <Head title="Ümumi baxış">
        <div className="adm-seg" role="group" aria-label="Dövr">
          {RANGES.map(([k, l]) => (
            <button key={k} type="button" aria-pressed={range === k} className={range === k ? "is-active" : ""} onClick={() => setRange(k)}>{l}</button>
          ))}
        </div>
      </Head>
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : <Body d={data} onMessages={() => go("conversations")} />}
    </section>
  );
}

function Body({ d, onMessages }: { d: O; onMessages: () => void }) {
  return (
    <>
      <div className="adm-tiles">
        <Tile label="Mesajlar" value={d.turns} hint={`${d.sessions} söhbət`}
              onClick={onMessages} />
        <Tile label="p50 / p95 gecikmə" value={<><span className="nowrap">{fmtMs(d.p50_ms)} /</span> <span className="nowrap">{fmtMs(d.p95_ms)}</span></>} hint={`maks ${fmtMs(d.max_ms)}`} />
        <Tile label="Cavab mənbəyi" value={`AI ${d.llm_pct}%`} hint={`sürətli yol ${d.fast_path_pct}% · ehtiyat ${d.fallback_pct}%`}
              tone={d.fallback_pct > 10 ? "bad" : undefined} />
        <Tile label="Xətalar" value={d.errors} hint="vaxt aşımı / istisna" tone={d.errors ? "bad" : d.turns ? "ok" : undefined} />
        <Tile label="AI xərci (ümumi)" value={fmtUsd(d.cost_usd)}
              hint={<>bu gün {fmtUsd(d.cost_today_usd)} · token istifadəsindən hesablanıb (siyahı qiymətləri){d.cost_unknown_turns ? ` · ${d.cost_unknown_turns} mesaj ~` : ""}</>} />
      </div>
      <div className="adm-grid2">
        <div className="adm-card">
          <h2>Saatlıq mesajlar və p95</h2>
          <HourChart hourly={d.hourly} />
        </div>
        <div className="adm-card">
          <h2>Canlı model</h2>
          <dl className="adm-dl">
            <dt>Profil</dt><dd>{d.llm_profile ?? "—"}</dd>
            <dt>Model</dt><dd>{d.model_live ?? "—"}</dd>
            <dt>Commit</dt><dd><code>{d.commit}</code></dd>
            <dt>Tokenlər</dt><dd>{formatCount(d.tokens.in)} giriş · {formatCount(d.tokens.out)} çıxış · {formatCount(d.tokens.cache_read)} keşdən</dd>
          </dl>
        </div>
        <div className="adm-card">
          <h2>Ən çox niyyətlər</h2>
          <Bars items={d.top_intents} />
        </div>
        <div className="adm-card">
          <h2>Ən çox istinad edilən bilik bazası kodları</h2>
          <Bars items={d.top_sources} />
        </div>
      </div>
    </>
  );
}

function Bars({ items }: { items: [string, number][] }) {
  if (!items.length) return <p className="adm-empty">Hələ məlumat yoxdur.</p>;
  const max = Math.max(...items.map(([, n]) => n));
  return (
    <ul className="adm-bars">
      {items.map(([k, n]) => (
        <li key={k}><span className="adm-bars__k">{k}</span><span className="adm-bars__track"><span style={{ width: `${(n / max) * 100}%` }} /></span><span className="adm-bars__n">{n}</span></li>
      ))}
    </ul>
  );
}

/** Two small charts over the same hours, each with its own scale (messages and milliseconds must not share an axis).
 *  Point at or tap an hour to read it; without that, the line above shows the latest hour. */
export function HourChart({ hourly }: { hourly: O["hourly"] }) {
  const [at, setAt] = useState<number | null>(null);
  const last = hourly[hourly.length - 1];
  if (!last) return <p className="adm-empty">Hələ məlumat yoxdur.</p>;
  const cur = (at === null ? undefined : hourly[at]) ?? last;
  const every = Math.ceil(hourly.length / 6);
  const bars = (name: string, value: (h: O["hourly"][number]) => number, text: (v: number) => string) => {
    const max = Math.max(...hourly.map(value), 1);
    return (
      <div className="adm-hours__plot">
        <p className="adm-hours__name">{name} <span>maks {text(max)}</span></p>
        <div className="adm-hours__bars">
          {hourly.map((h, i) => (
            <span key={h.hour} className={`adm-hours__col${h === cur ? " is-on" : ""}`} onPointerEnter={() => setAt(i)} onPointerDown={() => setAt(i)}>
              <i style={{ height: `${(value(h) / max) * 100}%` }} />
            </span>
          ))}
        </div>
      </div>
    );
  };
  return (
    <>
      <div className="adm-hours" aria-hidden="true" onPointerLeave={(e) => { if (e.pointerType === "mouse") setAt(null); }}>
        <p className="adm-hours__read"><strong>{fmtHour(cur.hour)}</strong> · {cur.turns} mesaj · p95 {fmtMs(cur.p95_ms)}</p>
        {bars("Mesajlar", (h) => h.turns, String)}
        {bars("p95 gecikmə", (h) => h.p95_ms, fmtMs)}
        <div className="adm-hours__axis">{hourly.map((h, i) => <span key={h.hour}>{i % every === 0 ? fmtHour(h.hour) : ""}</span>)}</div>
      </div>
      <div className="sr-only"><table>
        <caption>Saatlıq mesajlar və p95</caption>
        <thead><tr><th scope="col">Saat</th><th scope="col">Mesajlar</th><th scope="col">p95 gecikmə</th></tr></thead>
        <tbody>{hourly.map((h) => <tr key={h.hour}><th scope="row">{fmtHour(h.hour)}</th><td>{h.turns}</td><td>{fmtMs(h.p95_ms)}</td></tr>)}</tbody>
      </table></div>
    </>
  );
}

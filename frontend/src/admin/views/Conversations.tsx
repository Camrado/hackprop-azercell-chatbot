import { useState } from "react";
import { getSession, getSessions, type Turn } from "../api";
import { STATUS_LABEL, SOURCE_LABEL, RESULT_LABEL, SAFETY_LABEL, azn, fmtMs, fmtTime, fmtUsd } from "../fmt";
import { BackIcon } from "../../components/Icons";
import { Fact, Head, Pill, Stale, State, useData, type ViewProps } from "./common";

const FILTERS = ["", "escalated", "bought", "offer_pending", "declined", "blocked", "info"];

export function Conversations({ onUnauthorized, go, sid }: ViewProps & { sid: string | null }) {
  return sid ? <Detail sid={sid} onUnauthorized={onUnauthorized} go={go} /> : <List onUnauthorized={onUnauthorized} go={go} />;
}

function List({ onUnauthorized, go }: ViewProps) {
  const [status, setStatus] = useState("");
  const q = useData(() => getSessions(status), onUnauthorized, 10000, [status]);
  const { data, error } = q;
  return (
    <section>
      <Head title="Söhbətlər">
        <label className="adm-select"><span className="sr-only">Status</span>
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {FILTERS.map((f) => <option key={f} value={f}>{f ? `${STATUS_LABEL[f]} (${data?.counts[f] ?? 0})` : "Bütün statuslar"}</option>)}
          </select>
        </label>
      </Head>
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : data.rows.length === 0 ? <State error={null} empty="Söhbət yoxdur." /> : (
        <div className="adm-card adm-card--flush">
          <table className="adm-table adm-table--sessions" role="table">
            <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Vaxt</th><th role="columnheader" scope="col" className="num">Mesaj</th><th role="columnheader" scope="col">Son mesaj</th><th role="columnheader" scope="col">Status</th><th role="columnheader" scope="col">Mənbə</th></tr></thead>
            <tbody role="rowgroup">
              {data.rows.map((r) => (
                <tr key={r.session_id} role="row" className="adm-row" onClick={() => go("conversations", r.session_id)}>
                  <td role="cell" className="nowrap c-time">{fmtTime(r.last_ts)}</td>
                  <td role="cell" className="num c-turns" data-label="Mesaj">{r.turns}</td>
                  <td role="cell" className="c-text"><button type="button" className="adm-link" onClick={(e) => { e.stopPropagation(); go("conversations", r.session_id); }}>
                    <span className="adm-clamp">{r.last_user_message || "—"}</span></button></td>
                  <td role="cell" className="c-status"><Pill kind={r.status}>{STATUS_LABEL[r.status]}</Pill></td>
                  <td role="cell" className="nowrap c-origin" data-label="Mənbə">{r.origin === "ui" ? "Demo UI" : "/chat"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Detail({ sid, onUnauthorized, go }: ViewProps & { sid: string }) {
  const q = useData(() => getSession(sid), onUnauthorized, 0, [sid]);
  const { data, error } = q;
  return (
    <section>
      <Head title="Söhbət">
        <button type="button" className="btn btn--small adm-btn-ghost" onClick={() => go("conversations")}><BackIcon />Bütün söhbətlər</button>
      </Head>
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : (
        <>
          <p className="adm-sub"><code>{data.session_id}</code> <Pill kind={data.status}>{STATUS_LABEL[data.status]}</Pill></p>
          <ol className="adm-transcript">
            {data.turns.map((t, i) => <TurnView key={t.id ?? i} t={t} />)}
          </ol>
        </>
      )}
    </section>
  );
}

function TurnView({ t }: { t: Turn }) {
  return (
    <li className="adm-turn">
      <div className="adm-msg adm-msg--user"><span className="adm-msg__who">İstifadəçi · {fmtTime(t.ts)}</span>{t.user_message}</div>
      <div className="adm-msg adm-msg--bot"><span className="adm-msg__who">Assistent</span>{t.reply}</div>
      {!t.legacy && (
        <div className="adm-chips" role="group" aria-label="Diaqnostika">
          {t.decision && <Fact name="Qərar">{t.decision}</Fact>}
          {(t.intents ?? []).length > 0 && <Fact name="Niyyət">{t.intents?.join(", ")}</Fact>}
          {t.source_ids.length > 0 && <Fact name="Mənbə">{t.source_ids.join(", ")}</Fact>}
          {t.pack_id && <Fact name="Paket">{t.pack_id} · mobil {azn(t.mobile_q)} + pulqabı {azn(t.wallet_q)}</Fact>}
          {t.latency_ms != null && <Fact name="Gecikmə">{fmtMs(t.latency_ms)}</Fact>}
          {t.understand_source && <Fact name="Cavab">{SOURCE_LABEL[t.understand_source] ?? t.understand_source}</Fact>}
          {t.understand_source === "llm" && <Fact name="Xərc">{fmtUsd(t.cost_usd)}</Fact>}
          {t.purchase_result && <Pill kind={t.purchase_result}>{RESULT_LABEL[t.purchase_result] ?? t.purchase_result}</Pill>}
          {(t.safety ?? []).map((s) => <Pill key={s} kind="blocked">{SAFETY_LABEL[s] ?? s}</Pill>)}
          {t.rude && <Pill kind="info">kobud</Pill>}
          {t.escalated && <Pill kind="escalated">Operatora ötürülüb</Pill>}
          {(t.error || t.decision === "timeout" || t.decision === "error") && <Fact name="Xəta" bad>{t.error || t.decision}</Fact>}
        </div>
      )}
    </li>
  );
}

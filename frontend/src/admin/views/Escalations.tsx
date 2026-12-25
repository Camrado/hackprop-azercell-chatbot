import { getEscalations } from "../api";
import { fmtTime } from "../fmt";
import { Head, Stale, State, useData, type ViewProps } from "./common";

export function Escalations({ onUnauthorized, go }: ViewProps) {
  const q = useData(getEscalations, onUnauthorized, 10000);
  const { data, error } = q;
  return (
    <section>
      <Head title="Operatora ötürülənlər" />
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : data.rows.length === 0 ? <State error={null} empty="Operatora ötürülən söhbət yoxdur." /> : (
        <ul className="adm-cards">
          {data.rows.map((x, i) => (
            <li key={i} className="adm-card adm-esc">
              <div className="adm-card__meta">{fmtTime(x.ts)} · <code>{x.decision}</code>
                <button type="button" className="adm-link" onClick={() => go("conversations", x.session_id)}>Söhbəti aç</button></div>
              <p className="adm-quote"><span>İstifadəçi:</span> {x.user_message}</p>
              <div className="adm-summary"><span>Botun operator üçün xülasəsi</span>{x.support_summary}</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

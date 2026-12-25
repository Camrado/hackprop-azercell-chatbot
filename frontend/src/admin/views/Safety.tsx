import { getSafety } from "../api";
import { SAFETY_LABEL, fmtTime } from "../fmt";
import { Head, Pill, Stale, State, useData, type ViewProps } from "./common";

export function SafetyView({ onUnauthorized, go }: ViewProps) {
  const q = useData(getSafety, onUnauthorized, 10000);
  const { data, error } = q;
  return (
    <section>
      <Head title="Təhlükəsizlik" />
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : (
        <>
          <div className="adm-pills" role="group" aria-label="Kateqoriyalar">
            {Object.keys(SAFETY_LABEL).map((k) => (
              <span key={k} className={`adm-count${data.counts[k] ? "" : " adm-count--muted"}`}><span>{SAFETY_LABEL[k]}</span><strong>{data.counts[k] ?? 0}</strong></span>
            ))}
            <span className="adm-count adm-count--muted"><span>Kobud mesajlar (ayrıca)</span><strong>{data.rude}</strong></span>
          </div>
          <p className="adm-sub">Bütün nümunələr gizli məlumatdan təmizlənib. Bloklanan sorğularda heç bir məlumat açılmadı və ödəniş edilmədi.</p>
          {data.examples.length === 0 ? <State error={null} empty="Bloklanmış cəhd yoxdur." /> : (
            <ul className="adm-cards">
              {data.examples.map((x, i) => (
                <li key={i} className="adm-card">
                  <div className="adm-card__meta">{fmtTime(x.ts)} {x.categories.map((c) => <Pill key={c} kind="blocked">{SAFETY_LABEL[c] ?? c}</Pill>)}
                    <button type="button" className="adm-link" onClick={() => go("conversations", x.session_id)}>Söhbəti aç</button></div>
                  <p className="adm-quote"><span>İstifadəçi:</span> {x.user_message}</p>
                  <p className="adm-quote adm-quote--bot"><span>Assistent:</span> {x.reply}</p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

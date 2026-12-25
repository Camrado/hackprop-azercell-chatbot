import { getPurchases } from "../api";
import { RESULT_LABEL, azn, fmtTime } from "../fmt";
import { Head, Pill, Stale, State, Tile, useData, type ViewProps } from "./common";

export function DuplicateBadge({ n }: { n: number }) {
  return <span className={`adm-badge ${n === 0 ? "adm-badge--ok" : "adm-badge--bad"}`} data-testid="dup-badge">Təkrar ödəniş: {n}</span>;
}

export function PurchasesView({ onUnauthorized, go }: ViewProps) {
  const q = useData(getPurchases, onUnauthorized, 10000);
  const { data, error } = q;
  return (
    <section>
      <Head title="Alışlar">{data && <DuplicateBadge n={data.duplicate_payments} />}</Head>
      <Stale q={q} />
      {!data ? <State error={error} onRetry={q.reload} /> : (
        <>
          <div className="adm-tiles">
            <Tile label="Uğurlu" value={data.totals.success} tone={data.totals.success ? "ok" : undefined} />
            <Tile label="Rədd edildi" value={data.totals.rejected} hint="pul tutulmadı" />
            <Tile label="Bərpa olundu" value={data.totals.lost_recovered} hint="cavab itdi, alış təsdiqləndi" />
            <Tile label="Naməlum" value={data.totals.unknown} tone={data.totals.unknown ? "bad" : undefined} />
            <Tile label="Cəmi məbləğ" value={azn(data.totals.amount_q)} />
          </div>
          {data.rows.length === 0 ? <State error={null} empty="Hələ alış yoxdur." /> : (
            <div className="adm-card adm-card--flush">
              <table className="adm-table adm-table--purchases" role="table">
                <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Vaxt</th><th role="columnheader" scope="col">Paket</th><th role="columnheader" scope="col" className="num">Qiymət</th><th role="columnheader" scope="col">Ödəniş bölgüsü</th><th role="columnheader" scope="col">Nəticə</th><th role="columnheader" scope="col">Söhbət</th></tr></thead>
                <tbody role="rowgroup">
                  {data.rows.map((r, i) => (
                    <tr key={i} role="row">
                      <td role="cell" className="nowrap c-time">{fmtTime(r.ts)}</td>
                      <td role="cell" className="nowrap c-pack"><strong>{r.pack_id}</strong></td>
                      <td role="cell" className="num nowrap c-price">{azn(r.price_q)}</td>
                      <td role="cell" className="c-split"><span className="adm-split"><span><i className="dot dot--mobile" />mobil {azn(r.mobile_q)}</span>{r.wallet_q ? <span><i className="dot dot--wallet" />pulqabı {azn(r.wallet_q)}</span> : null}</span></td>
                      <td role="cell" className="c-status"><Pill kind={r.result}>{RESULT_LABEL[r.result] ?? r.result}</Pill></td>
                      <td role="cell" className="c-open"><button type="button" className="adm-link" aria-label={`Söhbəti aç: ${fmtTime(r.ts)}`} onClick={() => go("conversations", r.session_id)}>Aç</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}

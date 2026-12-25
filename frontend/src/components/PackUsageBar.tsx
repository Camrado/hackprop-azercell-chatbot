interface Props { pct: number; label: string }

export function PackUsageBar({ pct, label }: Props) {
  const v = Math.max(0, Math.min(100, pct));
  const tone = v >= 95 ? "high" : v >= 60 ? "mid" : "low";
  return (
    <div className="usage" role="progressbar" aria-valuenow={v} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <span className={`usage__fill usage__fill--${tone}`} style={{ width: `${v}%` }} />
    </div>
  );
}

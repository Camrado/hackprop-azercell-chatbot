// The dotted network globe behind the conversation/account seam. Decorative (aria-hidden).
// Its two arcs carry a pulse only while the assistant is working, so the motion means something.
const R = 300;
const TILT = (-18 * Math.PI) / 180;

/** Front half of a dotted sphere as zero-length round-capped strokes, bucketed by depth. */
function dots(): string[] {
  const buckets = ["", "", ""];
  for (let lat = -84; lat <= 84; lat += 6) {
    const phi = (lat * Math.PI) / 180;
    const n = Math.max(6, Math.round(64 * Math.cos(phi)));
    for (let i = 0; i < n; i++) {
      const lon = (i / n) * 2 * Math.PI;
      const x = Math.cos(phi) * Math.sin(lon);
      const y = Math.sin(phi);
      const z = Math.cos(phi) * Math.cos(lon);
      const ty = y * Math.cos(TILT) - z * Math.sin(TILT);
      const tz = y * Math.sin(TILT) + z * Math.cos(TILT);
      if (tz < 0.02) continue;
      const b = tz > 0.7 ? 2 : tz > 0.35 ? 1 : 0;
      buckets[b] += `M${(x * R).toFixed(1)} ${(ty * R).toFixed(1)}h0`;
    }
  }
  return buckets;
}
const DOTS = dots();

export function SignalField({ active }: { active: boolean }) {
  return (
    <svg className={`signal${active ? " is-active" : ""}`} viewBox="-340 -340 680 680" aria-hidden="true" focusable="false">
      {DOTS.map((d, i) => <path key={i} className={`signal__dots signal__dots--${i}`} d={d} />)}
      <g transform="rotate(-24)">
        <ellipse className="signal__arc" rx="326" ry="112" />
        <ellipse className="signal__arc signal__arc--pulse" rx="326" ry="112" pathLength={100} />
      </g>
      <g transform="rotate(38)">
        <ellipse className="signal__arc" rx="318" ry="150" />
        <ellipse className="signal__arc signal__arc--pulse" rx="318" ry="150" pathLength={100} />
      </g>
    </svg>
  );
}

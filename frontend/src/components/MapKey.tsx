import type { Roads } from "../lib/api";
import { useClock } from "../lib/clock";
import { CONGESTION, COLOR, ROUTE_COLORS } from "../lib/theme";
import { label, mono, Section, Square } from "./ui";

export function CongestionKey({ roads, speedScale }: { roads: Roads | null; speedScale: number }) {
  const hour = useClock((c) => Math.floor((c.end > c.start ? c.t : 8 * 3600) / 3600) % 24);
  return (
    <Section title="Congestion" aside={<span className={`${label} text-queued`}>Simulated</span>}>
      <div className="h-2 rounded-[1px]" style={{ background: `linear-gradient(90deg, ${CONGESTION.join(", ")})` }} />
      <div className={`${mono} mt-1 flex justify-between text-[10px] text-muted`}>
        <span>1.0×</span>
        <span>1.4×</span>
        <span>1.8×+</span>
      </div>
      {roads && (
        <p className="mt-1 text-xs text-muted">
          Travel time now: main roads{" "}
          <span className={`${mono} text-ink`}>{(roads.major_multiplier[hour] * speedScale).toFixed(2)}×</span>, others{" "}
          <span className={`${mono} text-ink`}>{(roads.other_multiplier[hour] * speedScale).toFixed(2)}×</span>
        </p>
      )}
    </Section>
  );
}

export function Legend() {
  const row = "flex items-center gap-2 text-xs";
  return (
    <Section title="Legend">
      <ul className="space-y-1.5">
        <li className={row}><Square color={COLOR.ink} size={12} />Dark store (SAMPLE)</li>
        <li className={row}><Square color={COLOR.queued} />Order waiting</li>
        <li className={row}><Square color={COLOR.muted} />Order on a bike</li>
        <li className={row}><Square color={COLOR.late} />Order at risk or late</li>
        <li className={row}>
          <span className="flex gap-0.5">
            {ROUTE_COLORS.map((c) => (
              <span key={c} className="inline-block h-2 w-2 rounded-full" style={{ background: c }} />
            ))}
          </span>
          Riders and their trails
        </li>
      </ul>
    </Section>
  );
}

import { useMemo } from "react";
import type { Scenario } from "../lib/api";
import { clock, useSimTime } from "../lib/clock";
import { hhmmss } from "../lib/format";
import { demandHistogram, type RunIndex } from "../lib/timeline";
import { label, mono } from "./ui";

const BUCKETS = 120;

/** Scrubber over a histogram of order arrivals. Disruption windows are marked underneath. */
export function Timeline({ index, scenario }: { index: RunIndex | null; scenario?: Scenario }) {
  const t = useSimTime(30);
  const bars = useMemo(() => (index ? demandHistogram(index.data, BUCKETS) : []), [index]);
  const max = Math.max(1, ...bars);
  const start = index?.data.window.start ?? 8 * 3600;
  const end = index?.data.window.end ?? 23 * 3600;
  const pct = (x: number) => `${Math.min(100, Math.max(0, ((x - start) / (end - start)) * 100))}%`;
  const step = end - start > 6 * 3600 ? 7200 : 900; // every 2 h for a day, every 15 min for the demo
  const labels: number[] = [];
  for (let x = Math.ceil(start / step) * step; x <= end; x += step) labels.push(x);

  return (
    <div className="shrink-0 border-t border-hair bg-bar px-4 pb-1 pt-2">
      <div className="flex items-baseline justify-between">
        <span className={label}>Orders arriving (simulated)</span>
        <span className={`${mono} text-xs text-muted`}>{index ? `${index.data.orders.length} orders` : ""}</span>
      </div>
      <div className="relative mt-1 h-11">
        <svg viewBox={`0 0 ${BUCKETS} 100`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full" aria-hidden>
          {bars.map((n, i) => (
            <rect
              key={i}
              x={i + 0.1}
              width={0.8}
              y={100 - (n / max) * 100}
              height={(n / max) * 100}
              className={start + (i / BUCKETS) * (end - start) <= t ? "fill-signal" : "fill-hair"}
            />
          ))}
        </svg>
        {scenario?.disruptions.map((d, i) => (
          <span
            key={i}
            title={`${d.type.replace(/_/g, " ")} from ${hhmmss(d.start, false)}`}
            className="absolute bottom-0 h-1 bg-late"
            // a dropout is a moment, not a period: mark it with a tick
            style={{ left: pct(d.start), width: d.end == null ? 4 : `calc(${pct(d.end)} - ${pct(d.start)})` }}
          />
        ))}
        {index && <span aria-hidden className="absolute inset-y-0 w-px bg-ink" style={{ left: pct(t) }} />}
        <input
          type="range"
          aria-label="Timeline"
          className="scrubber absolute inset-0 h-full w-full"
          min={start}
          max={end}
          step={30}
          value={index ? t : start}
          disabled={!index}
          onChange={(e) => clock.seek(Number(e.target.value))}
        />
      </div>
      <div className={`${mono} relative h-4 text-[10px] text-muted`}>
        {labels.map((h) => (
          <span key={h} className="absolute -translate-x-1/2 first:translate-x-0" style={{ left: pct(h) }}>
            {hhmmss(h, false)}
          </span>
        ))}
      </div>
    </div>
  );
}

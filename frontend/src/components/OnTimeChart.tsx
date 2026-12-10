import { useMemo } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSimTime } from "../lib/clock";
import { hhmmss } from "../lib/format";
import { COLOR } from "../lib/theme";
import type { RunIndex } from "../lib/timeline";

type Series = { index: RunIndex; name: string; color: string };

/** On-time % so far, one line per run, drawn up to the playback time. */
export function OnTimeChart({ series, start, end, height }: { series: Series[]; start: number; end: number; height: number }) {
  const t = useSimTime(300);
  const rows = useMemo(() => {
    const byTime = new Map<number, Record<string, number>>();
    for (const s of series) {
      s.index.data.metrics.forEach((m, i) => {
        if (i % 5 || m.on_time_pct == null) return; // every 5th minute is plenty at this size
        const row = byTime.get(m.t) ?? { t: m.t };
        row[s.name] = m.on_time_pct;
        byTime.set(m.t, row);
      });
    }
    return [...byTime.values()].sort((a, b) => a.t - b.t);
  }, [series.map((s) => s.index.data.run_id).join(",")]);

  const shown = rows.filter((r) => r.t <= t);
  const ticks: number[] = [];
  const step = end - start > 6 * 3600 ? 14400 : 1800; // every 4 hours, or half-hourly for a short run
  for (let h = Math.ceil(start / step) * step; h <= end; h += step) ticks.push(h);
  // fit the y-axis to the whole day so lines do not rescale while playing
  const lowest = Math.min(100, ...rows.flatMap((r) => series.map((s) => r[s.name] ?? 100)));
  const floor = Math.max(0, Math.floor((lowest - 5) / 10) * 10);
  const tick = { fill: COLOR.muted, fontSize: 10, fontFamily: "IBM Plex Mono" };

  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={shown} margin={{ top: 4, right: 18, bottom: 0, left: 0 }}>
          <XAxis dataKey="t" type="number" domain={[start, end]} tickFormatter={(v) => hhmmss(v, false)} tick={tick} stroke={COLOR.hair} ticks={ticks} />
          <YAxis domain={[floor, 100]} tick={tick} stroke={COLOR.hair} width={30} />
          <Tooltip
            isAnimationActive={false}
            contentStyle={{ background: COLOR.panel, border: `1px solid ${COLOR.hair}`, borderRadius: 4, fontSize: 12 }}
            labelStyle={{ color: COLOR.muted }}
            labelFormatter={(v) => hhmmss(Number(v), false)}
            formatter={(v) => `${Number(v).toFixed(1)}%`}
          />
          {series.map((s) => (
            <Line key={s.name} dataKey={s.name} stroke={s.color} strokeWidth={1.8} dot={false} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

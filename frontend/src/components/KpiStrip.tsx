import { useSimTime } from "../lib/clock";
import { num } from "../lib/format";
import { snapshotAt, type RunIndex } from "../lib/timeline";
import { label, mono } from "./ui";

/** Everything here is read from the backend's per-minute snapshots. */
export function KpiStrip({ index, compact }: { index: RunIndex | null; compact?: boolean }) {
  const t = useSimTime(60);
  const m = index ? snapshotAt(index.data, t) : null;
  const items = [
    { key: "on-time", name: "On-time", value: num(m?.on_time_pct, 1, "%"), tone: "" },
    { key: "avg", name: "Avg delivery", value: num(m?.avg_delivery_min, 1, " min"), tone: "" },
    ...(compact ? [] : [{ key: "riders", name: "Active riders", value: num(m?.active_riders), tone: "" }]),
    { key: "queued", name: "Queued", value: num(m?.queued), tone: m?.queued ? "text-queued" : "" },
    { key: "risk", name: "At risk", value: num(m?.at_risk), tone: m?.at_risk ? "text-late" : "" },
    { key: "km", name: "Km ridden", value: num(m?.km, 0), tone: "" },
  ];
  return (
    <dl className={`grid shrink-0 gap-px border-b border-hair bg-hair ${compact ? "grid-cols-5" : "grid-cols-3 md:grid-cols-6"}`}>
      {items.map((i) => (
        <div key={i.key} className={`bg-bar ${compact ? "px-2 py-1.5" : "px-4 py-2"}`}>
          <dt className={`${label} truncate`}>{i.name}</dt>
          <dd data-testid={`kpi-${i.key}`} className={`${mono} ${compact ? "text-sm" : "text-xl"} ${i.tone}`}>
            {i.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

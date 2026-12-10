import { useSimTime } from "../lib/clock";
import type { SimEvent } from "../lib/api";
import { hhmmss, title } from "../lib/format";
import { COLOR, riderColor } from "../lib/theme";
import { feedAt, type RunIndex } from "../lib/timeline";
import type { Selection } from "../map/layers";
import { label, mono, Square } from "./ui";

function describe(e: SimEvent, index: RunIndex): { text: string; color: string; target: Selection } {
  const order: Selection = e.order != null ? { kind: "order", id: e.order } : null;
  const store = (id?: number) => index.stores.get(id!)?.name.replace(" (SAMPLE)", "") ?? "store";
  switch (e.type) {
    case "ORDER_ASSIGNED":
      return {
        text: `Order ${e.order} to rider ${e.rider}${e.eta ? `, ETA ${hhmmss(e.eta, false)}` : ""}${e.at_risk ? ", likely late" : ""}`,
        color: riderColor(e.rider!),
        target: order,
      };
    case "ORDER_QUEUED":
      return { text: `Order ${e.order} queued: no rider free`, color: COLOR.queued, target: order };
    case "ORDER_AT_RISK":
      return { text: `Order ${e.order} at risk of missing 10 min`, color: COLOR.late, target: order };
    case "ORDER_DELIVERED":
      return {
        text: `Order ${e.order} delivered ${e.on_time ? "on time" : "late"} by rider ${e.rider}`,
        color: e.on_time ? COLOR.ontime : COLOR.late,
        target: order,
      };
    case "ORDER_FAILED":
      return { text: `Order ${e.order} failed: ${title(e.reason ?? "unknown")}`, color: COLOR.late, target: order };
    case "ORDER_REHOMED":
      return { text: `Order ${e.order} moved to ${store(e.to_store)}`, color: COLOR.queued, target: order };
    case "RIDER_DROPOUT":
      return { text: `Rider ${e.rider} going offline`, color: COLOR.late, target: { kind: "rider", id: e.rider! } };
    case "HOUR_CHANGE":
      return { text: `Simulated traffic updated for ${String(e.hour).padStart(2, "0")}:00`, color: COLOR.muted, target: null };
    default: {
      const kind = e.kind ?? "";
      const what = kind.startsWith("store_outage")
        ? `${store(e.store)} store ${kind.endsWith("start") ? "goes dark" : "reopens"}`
        : kind.startsWith("road_closure")
          ? `${kind.endsWith("start") ? "Closed" : "Reopened"}: ${e.label ?? "roads"} (simulated)`
          : `${e.riders?.length ?? 0} riders drop out`;
      return { text: what, color: COLOR.signal, target: null };
    }
  }
}

export function DispatchFeed({ index, onSelect }: { index: RunIndex | null; onSelect: (s: Selection) => void }) {
  const t = useSimTime(5);
  const events = index ? feedAt(index, t, 60) : [];
  return (
    <aside aria-label="Dispatch feed" className="flex min-h-0 flex-col border-l border-hair bg-panel">
      <h2 className={`${label} border-b border-hair px-3 py-2`}>Dispatch feed</h2>
      {events.length === 0 ? (
        <p className="px-3 py-3 text-xs text-muted">
          {index ? "Press Play. Decisions appear here as orders arrive." : "Run a simulation to see decisions."}
        </p>
      ) : (
        <ol className="min-h-0 flex-1 overflow-y-auto">
          {events.map((e) => {
            const d = describe(e, index!);
            return (
              <li key={`${e.t}-${e.type}-${e.order ?? ""}-${e.rider ?? e.kind ?? e.hour ?? ""}`} className="border-b border-hair">
                <button
                  type="button"
                  disabled={!d.target}
                  onClick={() => onSelect(d.target)}
                  className="flex w-full items-start gap-2 px-3 py-1.5 text-left text-xs enabled:hover:bg-bg"
                >
                  <span className={`${mono} text-muted`}>{hhmmss(e.t)}</span>
                  <span className="mt-1"><Square color={d.color} /></span>
                  <span>{d.text}</span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </aside>
  );
}

import type { RunStatus } from "../lib/api";
import { num, STRATEGY_NAME } from "../lib/format";
import { STRATEGY_COLOR } from "../lib/theme";
import { label, mono, Square } from "./ui";

type Row = { name: string; get: (r: RunStatus) => number | null | undefined; digits: number; better?: "high" | "low" };

// For OR-Tools a "decision" is one full re-solve; for the others it is one new order (as in bench.py).
const latency = (r: RunStatus, q: "p50" | "p95") =>
  r.strategy === "ortools" ? r.dispatcher?.solve_ms?.[q] : r.latency?.on_order[`${q}_ms`];

const ROWS: Row[] = [
  { name: "On-time %", get: (r) => r.summary?.on_time_pct, digits: 2, better: "high" },
  { name: "Average delivery, min", get: (r) => r.summary?.delivery_minutes.avg, digits: 2, better: "low" },
  { name: "Median delivery, min", get: (r) => r.summary?.delivery_minutes.p50, digits: 2, better: "low" },
  { name: "90th percentile, min", get: (r) => r.summary?.delivery_minutes.p90, digits: 2, better: "low" },
  { name: "Late orders", get: (r) => r.summary?.orders.late, digits: 0, better: "low" },
  { name: "Failed orders", get: (r) => r.summary?.orders.failed, digits: 0, better: "low" },
  { name: "Flagged at risk", get: (r) => r.summary?.orders.at_risk_flagged, digits: 0, better: "low" },
  { name: "Km ridden", get: (r) => r.summary?.total_km, digits: 0, better: "low" },
  { name: "Rider utilisation %", get: (r) => (r.summary ? r.summary.rider_utilization * 100 : null), digits: 1 },
  { name: "Orders per rider-hour", get: (r) => r.summary?.orders_per_rider_hour, digits: 2 },
  { name: "Longest queue", get: (r) => r.summary?.queue.max, digits: 0, better: "low" },
  { name: "Decision time p50, ms", get: (r) => latency(r, "p50"), digits: 2, better: "low" },
  { name: "Decision time p95, ms", get: (r) => latency(r, "p95"), digits: 2, better: "low" },
];

export function ResultsTable({ runs }: { runs: RunStatus[] }) {
  const solver = runs.find((r) => r.strategy === "ortools")?.dispatcher;
  return (
    <div className="overflow-x-auto">
      <table data-testid="results-table" className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-hair">
            <th className={`${label} py-1.5 pr-4 text-left`}>Whole day</th>
            {runs.map((r) => (
              <th key={r.id} className="py-1.5 pl-4 text-right font-cond text-xs font-semibold uppercase tracking-[0.14em]">
                <span className="mr-1.5"><Square color={STRATEGY_COLOR[r.strategy]} /></span>
                {STRATEGY_NAME[r.strategy]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((row) => {
            const values = runs.map(row.get);
            const known = values.filter((v): v is number => v != null);
            const best =
              row.better && new Set(known).size > 1 ? (row.better === "high" ? Math.max(...known) : Math.min(...known)) : null;
            return (
              <tr key={row.name} className="border-b border-hair">
                <th className="py-1 pr-4 text-left font-normal text-muted">{row.name}</th>
                {values.map((v, i) => (
                  <td key={runs[i].id} className={`${mono} py-1 pl-4 text-right ${v != null && v === best ? "text-ontime" : ""}`}>
                    {num(v, row.digits)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">
        Green marks the best value in a row. Decision time is wall-clock on this machine: per new order for Greedy and
        Insertion, per full re-solve for OR-Tools.
      </p>
      {solver?.solve_status && (
        <p className="mt-1 text-xs text-muted">
          OR-Tools solver results over <span className={mono}>{solver.solves}</span> re-solves (limit{" "}
          <span className={mono}>{solver.time_limit_s}</span> s):{" "}
          {Object.entries(solver.solve_status)
            .map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`)
            .join(", ")}
          . A feasible solution is not proven optimal.
        </p>
      )}
    </div>
  );
}

import { api, type BenchRun } from "../lib/api";
import { num, STRATEGY_NAME, title } from "../lib/format";
import { STRATEGY_COLOR } from "../lib/theme";
import { useFetch } from "../lib/useRuns";
import { label, mono, Notice, Square } from "../components/ui";

// The targets from the project brief; every measured value comes from /api/benchmarks.
const TARGET_P95_MS = 50;
const TARGET_DAY_S = 60;

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

/** mean across seeds, with the range when the seeds disagree (same presentation as docs/benchmarks.md). */
function Cell({ values, digits }: { values: (number | null | undefined)[]; digits: number }) {
  const xs = values.filter((x): x is number => x != null);
  if (!xs.length) return <>–</>;
  const lo = Math.min(...xs);
  const hi = Math.max(...xs);
  return (
    <>
      {num(mean(xs), digits)}
      {hi - lo > 10 ** -(digits + 1) && (
        <span className="block text-[10px] text-muted">
          {num(lo, digits)} to {num(hi, digits)}
        </span>
      )}
    </>
  );
}

const decision = (r: BenchRun, q: "p50" | "p95") =>
  r.strategy === "ortools" ? r.dispatcher.solve_ms?.[q] : r.latency.on_order[`${q}_ms`];

const COLUMNS: { name: string; digits: number; get: (r: BenchRun) => number | null | undefined }[] = [
  { name: "On-time %", digits: 1, get: (r) => r.summary.on_time_pct },
  { name: "Avg min", digits: 2, get: (r) => r.summary.delivery_minutes.avg },
  { name: "P90 min", digits: 2, get: (r) => r.summary.delivery_minutes.p90 },
  { name: "Late", digits: 0, get: (r) => r.summary.orders.late },
  { name: "Failed", digits: 0, get: (r) => r.summary.orders.failed },
  { name: "Km", digits: 0, get: (r) => r.summary.total_km },
  { name: "Rider use %", digits: 1, get: (r) => r.summary.rider_utilization * 100 },
  { name: "Decision p50 ms", digits: 2, get: (r) => decision(r, "p50") },
  { name: "Decision p95 ms", digits: 2, get: (r) => decision(r, "p95") },
  { name: "Wall s", digits: 1, get: (r) => r.wall_s },
];

const ORDER = ["greedy", "insertion", "ortools"];
const th = `${label} px-3 py-1.5 text-right`;
const td = `${mono} px-3 py-1.5 text-right align-top`;
const StrategyCell = ({ s }: { s: string }) => (
  <th className="whitespace-nowrap py-1.5 pr-3 text-left align-top font-normal">
    <span className="mr-2"><Square color={STRATEGY_COLOR[s]} /></span>
    {STRATEGY_NAME[s]}
  </th>
);

export function Benchmarks() {
  const { data, error } = useFetch(api.benchmarks);
  if (error) return <div className="p-4"><Notice tone="error">{error}</Notice></div>;
  if (!data) return <div className="p-4"><Notice>Loading benchmark results.</Notice></div>;

  const scenarios = [...new Set(data.runs.map((r) => r.scenario))].sort();
  const strategies = ORDER.filter((s) => data.runs.some((r) => r.strategy === s));
  const serialScenarios = [...new Set(data.serial_insertion.map((r) => r.scenario))].sort();

  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-8 p-5">
        <div>
          <h1 className="font-cond text-2xl font-semibold uppercase tracking-[0.14em]">Benchmarks</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            {data.runs.length} runs: {scenarios.length} scenarios, {strategies.length} strategies, {data.seeds.length}{" "}
            seeds, on identical orders per scenario and seed. Demand and traffic are SIMULATED; stores are SAMPLE
            locations. Measured {new Date(data.generated_at).toLocaleDateString("en-IN", { dateStyle: "medium" })} on{" "}
            {data.machine.cpu_count} logical cores, Python {data.machine.python}, OR-Tools {data.machine.ortools}.
          </p>
        </div>

        <section>
          <h2 className={`${label} mb-2`}>On-time % averaged over every run</h2>
          <div data-testid="bench-headline" className="grid gap-px border border-hair bg-hair sm:grid-cols-3">
            {strategies.map((s) => (
              <div key={s} className="bg-panel px-4 py-3">
                <div className="flex items-center gap-2">
                  <Square color={STRATEGY_COLOR[s]} />
                  <span className={label}>{STRATEGY_NAME[s]}</span>
                </div>
                <div className={`${mono} text-3xl`}>
                  {num(mean(data.runs.filter((r) => r.strategy === s).map((r) => r.summary.on_time_pct ?? 0)), 1, "%")}
                </div>
              </div>
            ))}
          </div>
        </section>

        {serialScenarios.length > 0 && (
          <section>
            <h2 className={`${label} mb-2`}>Insertion speed, measured one run at a time</h2>
            <p className="mb-2 max-w-3xl text-sm text-muted">
              Targets: 95th percentile decision under {TARGET_P95_MS} ms, and a full day under {TARGET_DAY_S} s.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full max-w-3xl border-collapse text-sm">
                <thead>
                  <tr className="border-b border-hair">
                    <th className={`${label} py-1.5 text-left`}>Scenario</th>
                    <th className={th}>p50 ms</th>
                    <th className={th}>p95 ms</th>
                    <th className={th}>Decision target</th>
                    <th className={th}>Day, s</th>
                    <th className={th}>Day target</th>
                  </tr>
                </thead>
                <tbody>
                  {serialScenarios.map((name) => {
                    const rs = data.serial_insertion.filter((r) => r.scenario === name);
                    const p95 = Math.max(...rs.map((r) => r.latency.on_order.p95_ms ?? 0));
                    const wall = Math.max(...rs.map((r) => r.wall_s));
                    const verdict = (ok: boolean) => (
                      <td className={`${td} ${ok ? "text-ontime" : "text-late"}`}>{ok ? "met" : "missed"}</td>
                    );
                    return (
                      <tr key={name} className="border-b border-hair">
                        <th className="py-1.5 text-left font-normal">{title(name)}</th>
                        <td className={td}>{num(mean(rs.map((r) => r.latency.on_order.p50_ms ?? 0)), 2)}</td>
                        <td className={td}>{num(p95, 2)}</td>
                        {verdict(p95 < TARGET_P95_MS)}
                        <td className={td}>{num(wall, 1)}</td>
                        {verdict(wall < TARGET_DAY_S)}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {scenarios.map((name) => (
          <section key={name}>
            <h2 className={`${label} mb-2`}>{title(name)}</h2>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-sm">
                <thead>
                  <tr className="border-b border-hair">
                    <th className={`${label} py-1.5 text-left`}>Strategy</th>
                    {COLUMNS.map((c) => <th key={c.name} className={th}>{c.name}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {strategies.map((s) => {
                    const rs = data.runs.filter((r) => r.scenario === name && r.strategy === s);
                    return (
                      <tr key={s} className="border-b border-hair">
                        <StrategyCell s={s} />
                        {COLUMNS.map((c) => (
                          <td key={c.name} className={td}>
                            <Cell values={rs.map(c.get)} digits={c.digits} />
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        ))}
        <p className="pb-4 text-xs text-muted">
          Mean over seeds, with the range underneath. Decision time is per new order for Greedy and Insertion, per full
          re-solve for OR-Tools. Timings in the scenario tables come from {data.workers} parallel workers and read slower
          than the one-at-a-time measurement above.
        </p>
      </div>
    </main>
  );
}

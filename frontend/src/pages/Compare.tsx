import { useEffect, useState, type FormEvent } from "react";
import type { ViewState } from "react-map-gl/maplibre";
import type { Roads, ScenarioList, Strategy } from "../lib/api";
import { api } from "../lib/api";
import { clock } from "../lib/clock";
import { STRATEGY_NAME, title } from "../lib/format";
import { STRATEGY_COLOR } from "../lib/theme";
import { useRuns } from "../lib/useRuns";
import { CityMap } from "../map/CityMap";
import { HOME_VIEW } from "../map/style";
import { KpiStrip } from "../components/KpiStrip";
import { OnTimeChart } from "../components/OnTimeChart";
import { ResultsTable } from "../components/ResultsTable";
import { Timeline } from "../components/Timeline";
import { Button, field, label, Notice, Square } from "../components/ui";

type Props = { scenarios: ScenarioList | null; roads: Roads | null; apiError: string | null; runIds: number[] };

export function Compare({ scenarios, roads, apiError, runIds }: Props) {
  const runs = useRuns(runIds);
  const indexes = runs.indexes;

  const [scenarioName, setScenario] = useState("dinner_rush");
  const [seed, setSeed] = useState("42");
  const [chosen, setChosen] = useState<Strategy[]>(["greedy", "insertion"]);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [view, setView] = useState<Partial<ViewState>>({ ...HOME_VIEW, zoom: 11.9 });

  useEffect(() => {
    const first = runs.statuses[0];
    if (!first) return;
    setScenario(first.scenario);
    setSeed(String(first.seed));
    setChosen(runs.statuses.map((s) => s.strategy));
  }, [runs.statuses[0]?.id]);

  useEffect(() => {
    if (indexes) {
      clock.load(
        Math.min(...indexes.map((i) => i.data.window.start)),
        Math.max(...indexes.map((i) => i.data.window.end)), // the slowest strategy finishes last
      );
    } else clock.load(0, 0);
    return () => clock.pause();
  }, [indexes]);

  const scenario = scenarios?.scenarios.find((s) => s.name === (indexes?.[0].data.scenario ?? scenarioName));
  const waiting = runIds.length > 0 && !indexes && !runs.error;
  const longest = indexes?.reduce((a, b) => (b.data.window.end > a.data.window.end ? b : a));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setSubmitError(null);
    try {
      const order = scenarios!.strategies.filter((s) => chosen.includes(s));
      const { run_ids } = await api.compare(scenarioName, Number(seed), order);
      location.hash = `#/compare?runs=${run_ids.join(",")}`;
    } catch (err) {
      setSubmitError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  const toggle = (s: Strategy) => setChosen((c) => (c.includes(s) ? c.filter((x) => x !== s) : [...c, s]));

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <form onSubmit={submit} className="flex shrink-0 flex-wrap items-end gap-4 border-b border-hair bg-panel px-4 py-2">
        <label className="w-44">
          <span className={label}>Scenario</span>
          <select className={field} value={scenarioName} onChange={(e) => setScenario(e.target.value)}>
            {scenarios?.scenarios.map((s) => (
              <option key={s.name} value={s.name}>{title(s.name)}</option>
            ))}
          </select>
        </label>
        <label className="w-20">
          <span className={label}>Seed</span>
          <input className={`${field} font-mono`} type="number" min={0} required value={seed} onChange={(e) => setSeed(e.target.value)} />
        </label>
        <fieldset>
          <legend className={label}>Strategies (two or three)</legend>
          <div className="flex h-8 items-center gap-4">
            {scenarios?.strategies.map((s) => (
              <label key={s} className="flex items-center gap-1.5 text-sm">
                <input type="checkbox" className="accent-signal" checked={chosen.includes(s)} onChange={() => toggle(s)} />
                {STRATEGY_NAME[s]}
              </label>
            ))}
          </div>
        </fieldset>
        <Button primary type="submit" disabled={!scenarios || chosen.length < 2 || submitting || waiting}>
          {waiting ? "Simulating…" : "Compare"}
        </Button>
        <span className="pb-1.5 text-xs text-muted">Every strategy gets the same orders.</span>
        {submitError && <span role="alert" className="pb-1.5 text-xs text-late">{submitError}</span>}
      </form>

      {(apiError || runs.error || !indexes) && (
        <div className="p-4">
          {apiError ? (
            <Notice tone="error">{apiError}</Notice>
          ) : runs.error ? (
            <Notice tone="error">{runs.error}</Notice>
          ) : waiting ? (
            <Notice>
              Simulating:{" "}
              {runs.statuses.map((s) => `${STRATEGY_NAME[s.strategy]} ${s.status}`).join(", ") || "queued"}. Runs execute
              one at a time so their timings are fair.
              <span className="ml-2 font-mono">{runs.elapsed}s</span>
            </Notice>
          ) : (
            <Notice>Choose a scenario and at least two strategies, then press Compare.</Notice>
          )}
        </div>
      )}

      {indexes && (
        <>
          <div className={`grid shrink-0 gap-px bg-hair ${indexes.length === 3 ? "lg:grid-cols-3" : "lg:grid-cols-2"}`}>
            {indexes.map((index) => (
              <section key={index.data.run_id} className="flex h-[min(58vh,560px)] min-h-96 flex-col bg-bg">
                <h2 className="flex items-center gap-2 border-b border-hair bg-bar px-3 py-1.5 font-cond text-sm font-semibold uppercase tracking-[0.16em]">
                  <Square color={STRATEGY_COLOR[index.data.strategy]} size={10} />
                  {STRATEGY_NAME[index.data.strategy]}
                </h2>
                <KpiStrip index={index} compact />
                <div data-testid="map" className="relative min-h-0 flex-1">
                  <CityMap index={index} roads={roads} speedScale={scenario?.speed_scale ?? 1} view={view} onView={setView} />
                </div>
              </section>
            ))}
          </div>
          <Timeline index={longest!} scenario={scenario} />
          <div className="grid shrink-0 gap-6 border-t border-hair p-4 lg:grid-cols-2">
            <div>
              <h2 className={`${label} mb-2`}>On-time % so far</h2>
              <OnTimeChart
                height={260}
                start={Math.min(...indexes.map((i) => i.data.window.start))}
                end={longest!.data.window.end}
                series={indexes.map((index) => ({
                  index,
                  name: STRATEGY_NAME[index.data.strategy],
                  color: STRATEGY_COLOR[index.data.strategy],
                }))}
              />
              <ul className="mt-2 flex gap-4 text-xs">
                {indexes.map((i) => (
                  <li key={i.data.run_id} className="flex items-center gap-1.5">
                    <Square color={STRATEGY_COLOR[i.data.strategy]} />
                    {STRATEGY_NAME[i.data.strategy]}
                  </li>
                ))}
              </ul>
            </div>
            <ResultsTable runs={runs.statuses} />
          </div>
        </>
      )}
    </div>
  );
}

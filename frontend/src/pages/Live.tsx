import { useEffect, useState, type FormEvent } from "react";
import type { CopilotStatus, Roads, ScenarioList, Strategy } from "../lib/api";
import { api } from "../lib/api";
import { clock } from "../lib/clock";
import { STRATEGY_NAME, title } from "../lib/format";
import { STRATEGY_COLOR } from "../lib/theme";
import { useFetch, useRuns } from "../lib/useRuns";
import { CityMap } from "../map/CityMap";
import type { Selection } from "../map/layers";
import { Copilot } from "../components/Copilot";
import { DetailCard } from "../components/DetailCard";
import { DispatchFeed } from "../components/DispatchFeed";
import { KpiStrip } from "../components/KpiStrip";
import { CongestionKey, Legend } from "../components/MapKey";
import { OnTimeChart } from "../components/OnTimeChart";
import { Timeline } from "../components/Timeline";
import { Button, field, label, Notice, Section } from "../components/ui";

type Props = { scenarios: ScenarioList | null; roads: Roads | null; apiError: string | null; runId: number | null; demo: boolean };

// The 60-second demo: one simulated hour of the `demo` scenario at 60x. Script: docs/demo.md
const DEMO = { scenario: "demo", strategy: "insertion" as Strategy, seed: 42, speed: 60 as const, simSeconds: 3600 };

export function Live({ scenarios, roads, apiError, runId, demo }: Props) {
  const run = useRuns(runId ? [runId] : []);
  const copilot: CopilotStatus | null = useFetch(api.copilot).data; // hidden unless the backend says it is on
  const index = run.indexes?.[0] ?? null;
  const status = run.statuses[0];

  const [form, setForm] = useState<{ scenario: string; strategy: Strategy; seed: string }>({
    scenario: "normal",
    strategy: "insertion",
    seed: "42",
  });
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [follow, setFollow] = useState(false);
  const [hexagons, setHexagons] = useState(false);

  // show what is on screen in the form
  useEffect(() => {
    if (status) setForm({ scenario: status.scenario, strategy: status.strategy, seed: String(status.seed) });
  }, [status?.id]);

  useEffect(() => {
    setSelection(null);
    setFollow(false);
    if (index) {
      clock.load(index.data.window.start, index.data.window.end);
      if (demo && index.data.scenario === DEMO.scenario) clock.playFor(DEMO.speed, DEMO.simSeconds);
    } else clock.load(0, 0);
    return () => clock.pause();
  }, [index, demo]);

  const scenario = scenarios?.scenarios.find((s) => s.name === (index?.data.scenario ?? form.scenario));
  const speedScale = scenario?.speed_scale ?? 1;
  const waiting = !!runId && !index && !run.error;

  async function start(scenario: string, strategy: Strategy, seed: number, isDemo = false) {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const { run_id } = await api.createRun(scenario, strategy, seed);
      location.hash = `#/live?run=${run_id}${isDemo ? "&demo=1" : ""}`;
    } catch (err) {
      setSubmitError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    start(form.scenario, form.strategy, Number(form.seed));
  }

  const select = (s: Selection) => {
    setSelection(s);
    if (s?.kind !== "rider") setFollow(false);
  };

  return (
    <>
      <KpiStrip index={index} />
      <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[260px_minmax(0,1fr)_300px] lg:grid-rows-[minmax(0,1fr)] lg:overflow-hidden">
        <div className="order-2 min-h-0 border-r border-hair bg-panel lg:order-1 lg:overflow-y-auto">
          <Section title="Simulation run">
            <form onSubmit={submit} className="space-y-2">
              <label className="block">
                <span className={label}>Scenario</span>
                <select className={field} value={form.scenario} onChange={(e) => setForm({ ...form, scenario: e.target.value })}>
                  {scenarios?.scenarios.map((s) => (
                    <option key={s.name} value={s.name}>{title(s.name)}</option>
                  ))}
                </select>
              </label>
              <div className="grid grid-cols-[1fr_72px] gap-2">
                <label className="block">
                  <span className={label}>Strategy</span>
                  <select className={field} value={form.strategy} onChange={(e) => setForm({ ...form, strategy: e.target.value as Strategy })}>
                    {scenarios?.strategies.map((s) => (
                      <option key={s} value={s}>{STRATEGY_NAME[s]}</option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className={label}>Seed</span>
                  <input className={`${field} font-mono`} type="number" min={0} required value={form.seed} onChange={(e) => setForm({ ...form, seed: e.target.value })} />
                </label>
              </div>
              <Button primary type="submit" className="w-full" disabled={!scenarios || submitting || waiting}>
                {waiting ? "Simulating…" : "Run simulation"}
              </Button>
              <Button
                className="w-full"
                disabled={!scenarios || submitting || waiting}
                onClick={() => start(DEMO.scenario, DEMO.strategy, DEMO.seed, true)}
              >
                Play 60-second demo
              </Button>
            </form>
            <p className="mt-2 text-xs text-muted">{scenarios?.scenarios.find((s) => s.name === form.scenario)?.description}</p>
            {submitError && <p role="alert" className="mt-2 text-xs text-late">{submitError}</p>}
          </Section>
          {copilot?.enabled && index && <Copilot status={copilot} runId={index.data.run_id} onSelect={select} />}
          <Section title="On-time so far">
            {index ? (
              <OnTimeChart
                height={96}
                start={index.data.window.start}
                end={index.data.window.end}
                series={[{ index, name: STRATEGY_NAME[index.data.strategy], color: STRATEGY_COLOR[index.data.strategy] }]}
              />
            ) : (
              <p className="text-xs text-muted">No run loaded.</p>
            )}
          </Section>
          <CongestionKey roads={roads} speedScale={speedScale} />
          <Legend />
          <Section title="Layers">
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" className="accent-signal" checked={hexagons} onChange={(e) => setHexagons(e.target.checked)} />
              Demand in the last simulated hour
            </label>
          </Section>
        </div>

        <div data-testid="map" className="relative order-1 h-[60vh] min-h-0 lg:order-2 lg:h-auto">
          <CityMap
            index={index}
            roads={roads}
            speedScale={speedScale}
            hexagons={hexagons}
            selection={selection}
            onSelect={select}
            follow={follow}
            onUnfollow={() => setFollow(false)}
          />
          <div className="pointer-events-none absolute inset-x-3 top-3 z-10 flex flex-col items-start gap-2 *:pointer-events-auto">
            {apiError && <Notice tone="error">{apiError}</Notice>}
            {run.error && <Notice tone="error">{run.error}</Notice>}
            {!runId && !apiError && <Notice>Pick a scenario and press Run simulation to replay a day of dispatching.</Notice>}
            {waiting && (
              <Notice>
                {status?.status === "done" ? "Loading playback" : `Simulating a full day (${status?.status ?? "queued"})`}
                <span className="ml-2 font-mono">{run.elapsed}s</span>
              </Notice>
            )}
            {index && selection && (
              <DetailCard index={index} selection={selection} onSelect={select} follow={follow} onFollow={setFollow} />
            )}
          </div>
        </div>

        <div className="order-3 flex h-80 min-h-0 flex-col *:flex-1 lg:h-auto">
          <DispatchFeed index={index} onSelect={select} />
        </div>
      </div>
      <Timeline index={index} scenario={scenario} />
    </>
  );
}

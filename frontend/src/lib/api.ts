// The only place that talks to the backend. Types mirror backend/app/schemas.

export type Strategy = "greedy" | "insertion" | "ortools";

export type Scenario = {
  name: string;
  description: string;
  start: number; // sim seconds since midnight
  end: number;
  riders: number;
  capacity: number;
  speed_scale: number;
  disruptions: { type: string; start: number; end: number | null }[];
};
export type ScenarioList = { scenarios: Scenario[]; strategies: Strategy[] };

export type Latency = {
  count: number;
  p50_ms: number | null;
  p95_ms: number | null;
  max_ms: number | null;
  mean_ms: number | null;
};

export type Summary = {
  orders: {
    total: number;
    delivered: number;
    failed: number;
    on_time: number;
    late: number;
    at_risk_flagged: number;
    infeasible_best_case: number;
  };
  on_time_pct: number | null;
  delivery_minutes: { avg: number | null; p50: number | null; p90: number | null };
  total_km: number;
  rider_utilization: number;
  orders_per_rider_hour: number;
  queue: { max: number; avg: number };
};

export type DispatcherStats = {
  solves?: number;
  solve_status?: Record<string, number>;
  solve_ms?: { p50: number; p95: number; max: number };
  time_limit_s?: number;
};

export type RunLatency = { on_order: Latency; on_tick: Latency };

export type RunStatus = {
  id: number;
  scenario: string;
  strategy: Strategy;
  seed: number;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  wall_seconds: number | null;
  summary: Summary | null;
  latency: RunLatency | null;
  dispatcher: DispatcherStats | null;
};

export type Store = { id: number; key: string; name: string; lon: number; lat: number };
export type Waypoint = [lon: number, lat: number, t: number];
export type Trip = { rider_id: number; home_store_id: number; path: Waypoint[] };

export type Order = {
  id: number;
  store_id: number;
  zone: string;
  lon: number;
  lat: number;
  created_at: number;
  deadline: number;
  prep_s: number;
  assigned_at: number | null;
  picked_up_at: number | null;
  delivered_at: number | null;
  rider_id: number | null;
  status: string;
  at_risk: boolean;
  fail_reason: string | null;
};

export type SimEvent = {
  t: number;
  type: string;
  order?: number;
  rider?: number;
  store?: number;
  from_store?: number;
  to_store?: number;
  from_rider?: number;
  at_risk?: boolean;
  on_time?: boolean;
  eta?: number | null;
  state?: string;
  reason?: string;
  kind?: string;
  label?: string;
  riders?: number[];
  hour?: number;
};

export type Snapshot = {
  t: number;
  created: number;
  delivered: number;
  failed: number;
  on_time: number;
  on_time_pct: number | null;
  avg_delivery_min: number | null;
  active_riders: number;
  idle_riders: number;
  offline_riders: number;
  queued: number;
  open_orders: number;
  at_risk: number;
  km: number;
};

export type Playback = {
  run_id: number;
  scenario: string;
  strategy: Strategy;
  seed: number;
  data_notice: string;
  window: { start: number; end: number };
  stores: Store[];
  trips: Trip[];
  orders: Order[];
  events: SimEvent[];
  metrics: Snapshot[];
};

export type Road = { major: boolean; path: [number, number][] };
export type Roads = {
  notice: string;
  major_multiplier: number[];
  other_multiplier: number[];
  roads: Road[];
};

export type BenchRun = {
  scenario: string;
  strategy: Strategy;
  seed: number;
  summary: Summary;
  latency: RunLatency;
  dispatcher: DispatcherStats;
  wall_s: number;
};
export type Benchmarks = {
  generated_at: string;
  machine: Record<string, string | number>;
  workers: number;
  seeds: number[];
  runs: BenchRun[];
  serial_insertion: BenchRun[];
};

export type CopilotStatus = { enabled: boolean; provider: string | null; model: string | null; detail: string | null };
export type CopilotRow = { id: string; time: string; t: number; order?: number; rider?: number; [k: string]: unknown };
export type CopilotAnswer = { answered: boolean; answer: string | null; citations: CopilotRow[]; message: string | null };

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError("The API is not reachable. Start it with `docker compose up`.", 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

const post = <T>(url: string, body: unknown) =>
  request<T>(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  scenarios: () => request<ScenarioList>("/api/scenarios"),
  roads: () => request<Roads>("/api/network/roads"),
  benchmarks: () => request<Benchmarks>("/api/benchmarks"),
  createRun: (scenario: string, strategy: Strategy, seed: number) =>
    post<{ run_id: number }>("/api/runs", { scenario, strategy, seed }),
  compare: (scenario: string, seed: number, strategies: Strategy[]) =>
    post<{ run_ids: number[] }>("/api/compare", { scenario, seed, strategies }),
  run: (id: number) => request<RunStatus>(`/api/runs/${id}`),
  playback: (id: number) => request<Playback>(`/api/runs/${id}/playback`),
  copilot: () => request<CopilotStatus>("/api/copilot"),
  ask: (id: number, question: string) => post<CopilotAnswer>(`/api/runs/${id}/ask`, { question }),
};

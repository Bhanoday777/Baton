# BATON — MASTER BRIEF

> Claude Code loads this file automatically. Phase prompts live in `docs/phases.md`; I paste one per phase.

---

# PART A — THE BRIEF (always in context)

## 1. Who you are and what we're building

Act as a senior backend + geospatial + operations-research engineer pairing with me. I must be able to **explain and defend every part of this in a software engineering interview**, so prefer clear, testable code over clever code, and explain non-obvious decisions in short comments or in `docs/decisions.md`.

**Baton** is a **live dispatch and routing simulator for 10-minute quick-commerce delivery in Bengaluru**.

A simulated city runs on a real OpenStreetMap road network. Orders arrive continuously throughout a simulated day. Each order must be delivered within a 10-minute promise from one of several dark stores. A **dispatch algorithm** decides, within milliseconds, which rider takes each new order and in what sequence. Riders move along real roads at speeds that change with (simulated) time-of-day traffic.

The point of the project is to **compare dispatch strategies on identical inputs**:

| Strategy | Role |
|---|---|
| `greedy` | Baseline: nearest idle rider at the order's store, else queue. |
| `insertion` | **My own algorithm** and the main contribution: cheapest feasible insertion into riders' existing routes, respecting capacity and deadlines. |
| `ortools` | Quality reference: periodic full re-solve of open orders with Google OR-Tools (pickup-and-delivery with time windows), with a time limit. |

The headline result is a benchmark table like: *"Insertion reaches X% on-time, within Y% of OR-Tools' quality, at Z× lower decision latency."*

This is **not** a static route planner, a CRUD app, or a Blinkit clone. Do not use any real company's name, logo or branding in the UI.

## 2. Scope

**In scope (MVP, 3 weeks):**
- Bounded Bengaluru road network (OSMnx), cached to disk.
- My own Dijkstra and A* on travel-time weights.
- Discrete-event simulation with seeded, reproducible order arrivals.
- Three dispatch strategies (above) behind one interface.
- Scenario files (normal, dinner rush, rain, store outage, rider dropout, road closure).
- Postgres + PostGIS persistence of runs, orders, events and summaries.
- FastAPI backend that runs simulations and serves playback data.
- Frontend with two screens: **Live** (animated playback) and **Compare** (strategies side by side), plus a **Benchmarks** table.
- Tests (unit, invariant/property, API, a few Playwright smoke tests) and a reproducible `bench.py`.

**Out of scope (do NOT build unless I ask):** auth/users, CRUD forms for vehicles/depots/deliveries, CSV import, settings pages, live traffic APIs, multi-city support, Redis, Celery, microservices, Kubernetes, 3D buildings, an AI assistant (optional stretch in Phase 6 only).

## 3. Stack

- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, PostgreSQL 16 + PostGIS.
- **Geo/algorithms:** OSMnx, NetworkX (only as a test oracle and for graph storage; my own Dijkstra/A* do the routing), NumPy, Shapely, Google OR-Tools.
- **Frontend:** Vite + React + TypeScript, Tailwind CSS, `react-map-gl` (MapLibre) + `deck.gl` (`TripsLayer`, `PathLayer`, `ScatterplotLayer`, optional `HexagonLayer`), Zustand only if state gets messy, Recharts for small charts.
- **Map tiles:** OpenFreeMap (free, no key) with a custom dark style. Optional fully offline mode with a local PMTiles file. Show OpenStreetMap attribution.
- **Infra/testing:** Docker Compose (db + api + web), pytest, Hypothesis, Playwright, GitHub Actions CI.
- **Rules:** free and open-source only. No paid APIs, no Google Maps Platform, no API keys required to run the core app.

## 4. Repository layout (keep it lean)

```text
baton/
├── backend/
│   ├── app/            # FastAPI: main.py, api/, db/ (models, session), schemas/
│   ├── engine/
│   │   ├── graph.py        # load/cache network, speeds, snapping, hour-bucket weights
│   │   ├── routing.py      # my Dijkstra + A*, path cache, store→all-nodes trees
│   │   ├── demand.py       # seeded order generator (Poisson by zone × hour)
│   │   ├── simulator.py    # discrete-event loop (heapq), state, metrics
│   │   ├── dispatch/       # base.py, greedy.py, insertion.py, ortools_pdp.py
│   │   ├── scenarios.py    # load/validate scenario YAML
│   │   └── metrics.py
│   ├── scenarios/      # *.yaml
│   ├── tests/
│   └── bench.py
├── frontend/           # src/: pages/ (Live, Compare, Benchmarks), components/, map/, lib/
├── data/               # cached graph (gitignored), sample stores (labelled SAMPLE)
├── docs/               # architecture.md, decisions.md, algorithms.md
├── docker-compose.yml
├── .env.example
└── README.md
```

The frontend never contains routing or dispatch logic. It only plays back what the backend computed.

## 5. The engine — exact specification

### 5.1 Road network
- Bounding box (adjust slightly if needed): **north 12.990, south 12.900, east 77.680, west 77.590** (Koramangala, HSR, Indiranagar, BTM). Network type `drive`, directed, one-ways respected. Keep the largest strongly connected component and log what was dropped.
- Download once with OSMnx, save as GraphML in `data/`, load from disk afterwards. Never query Overpass during normal use.
- Edge travel time = length / speed, with two-wheeler speeds by road class (document them): primary 22 km/h, secondary 20, tertiary 18, residential/other 14.
- **Simulated traffic:** hour-bucket multipliers on travel time, for example 08–10 ×1.3, 10–17 ×1.0, 17–21 ×1.6 on primary/secondary (×1.3 on others), 21–23 ×1.1. Scenarios can scale these (rain ×1.4) or close edges. Label this as *simulated* everywhere.
- Snapping: map any coordinate to the nearest reachable node. Reject points outside the bbox.

### 5.2 Routing (my implementation)
- `dijkstra(G, src, dst, weight)` and `astar(G, src, dst, weight)` with `heapq`, returning (cost, node path).
- A* heuristic must be **admissible**: haversine distance ÷ the maximum possible speed in the current hour bucket. Document why.
- Speed-ups: precompute single-source shortest-path trees from each store per hour bucket; LRU-cache node→node results keyed by (u, v, hour bucket, closure-set version).
- Return edge-level geometry so riders move along real road shapes.

### 5.3 Demand
- Seeded `numpy.random.Generator`. Orders arrive as a Poisson process whose rate depends on **zone × hour** (dinner peak 19:00–21:00, Koramangala busiest). Each order gets a customer node sampled within its zone, the store with the shortest travel time, `created_at`, `deadline = created_at + 10 min`, prep time 90–150 s, drop-off service time 60 s.
- Stores (SAMPLE data, approximate, snap to network): Koramangala (12.9352, 77.6245), Indiranagar (12.9719, 77.6412), HSR (12.9116, 77.6474).
- Default fleet: 20 riders, bag capacity 4, each with a home store.

### 5.4 Simulator
- **Discrete-event** loop with a `heapq` of events: `ORDER_CREATED`, `DISPATCH`, `RIDER_ARRIVE_STORE`, `PICKUP_READY`, `RIDER_ARRIVE_CUSTOMER`, `RIDER_IDLE`, `HOUR_CHANGE`, `DISRUPTION`. Simulation time is separate from wall-clock time; a full day runs in seconds.
- Rider states: `idle`, `to_store`, `waiting_pickup`, `delivering`, `returning`, `offline`.
- On `HOUR_CHANGE` or a disruption: update weights, re-route remaining legs, and let the strategy re-plan if it wants.
- Deterministic: the same scenario + seed + strategy gives byte-identical summaries.
- Output for playback: per rider, a list of `[lon, lat, t]` waypoints (edge-level), plus all events and per-minute metric snapshots.

### 5.5 Dispatch interface
```python
class Dispatcher(Protocol):
    name: str
    def on_order(self, order, state) -> Assignment: ...      # must be fast
    def on_tick(self, state) -> list[Assignment]: ...         # optional periodic re-plan
```
- **greedy:** nearest idle rider at the order's store by travel time; otherwise queue and assign the next rider who frees up.
- **insertion (core):** for every rider with spare capacity, try inserting the order's pickup (store) and drop into every valid position of their remaining plan (pickup before drop; capacity never exceeded). Cost = added travel time + λ × added lateness across all orders on that route. Pick the minimum. If no insertion keeps every deadline, choose the least-late option and mark the order `at_risk`. Record decision latency. Document complexity, roughly O(R · k²) per order.
- **ortools:** every 60 s of sim time, re-solve all unpicked orders as a pickup-and-delivery problem with capacities and time windows, with a 1 s time limit. Report solver status honestly (optimal / feasible / no solution) and its latency.

### 5.6 Metrics (all computed, never hard-coded)
On-time %, p50/p90/avg delivery minutes, late count, at-risk count, total km, rider utilization, orders per rider-hour, queue length over time, and decision latency p50/p95 per strategy.

## 6. Persistence (PostGIS)
Tables: `stores` (geom Point 4326), `scenarios`, `simulation_runs` (scenario, strategy, seed, status, timings, `summary` jsonb), `orders` (run_id, ids, sim times, store_id, customer geom, deadline, rider_id, status), `events` (run_id, t, type, payload jsonb; index on (run_id, t)), `metric_snapshots` (run_id, t, metrics jsonb). GiST indexes on geometry. Store rider trajectories as one compressed JSON blob per run, not one row per point. Alembic migrations.

## 7. API
```
GET  /api/health
GET  /api/network/info                      # bbox, node/edge counts, cache status
GET  /api/scenarios
POST /api/runs        {scenario, strategy, seed} -> {run_id}   (background task)
GET  /api/runs/{id}                         # status + summary
GET  /api/runs/{id}/playback                # trips, events, metric series, stores
POST /api/compare     {scenario, seed, strategies[]} -> {run_ids}
GET  /api/benchmarks                        # latest bench.py results
```
Pydantic schemas, OpenAPI docs, meaningful errors. Long runs execute in a background task; the client polls status.

## 8. Frontend — follow this design exactly
The UI must look like a **printed transit map / control room**, not a generic AI dashboard.
- **Tokens:** background `#0E0E0C`, bars `#121210`, panels `#151513`, hairlines `#2A2925`, text `#EDEAE3`, muted `#9C978B`, signal accent `#FF5A1F`, on-time `#2FA36B`, queued `#E8B10C`, late `#E5484D`. Rider route palette: `#FF5A1F #E8B10C #2FA36B #4A90C2 #D96C9A #C7C2B5` (cycle). Congestion: `#3E8E5E → #C98F1E → #C2413A`.
- **Type:** IBM Plex Sans Condensed (uppercase labels, letter-spaced), IBM Plex Sans (body), IBM Plex Mono (all numbers and times).
- **Style rules:** flat panels with 1 px hairlines, 4 px corners, **no glows, no glassmorphism/backdrop blur, no gradients** except the congestion scale, no emoji, no purple/cyan neon.
- **Live screen layout:** header (brand, SIMULATING badge, sim clock, play/pause, 1×/10×/60×, Live/Compare switch) → KPI strip (on-time, avg delivery, active riders, queued, at risk, km) → full-bleed map with a left panel (on-time trend, congestion key, legend) and a right **dispatch feed** → bottom timeline scrubber with a demand histogram.
- **Map:** dark graphite basemap; roads coloured by congestion; stores as bold off-white squares; pending orders as small squares with a pulse on creation; at-risk orders red; riders as dots with a dark outline and per-rider coloured `TripsLayer` trails; optional demand hexagons in accent tint. Click a rider to follow it and see its plan; click an order to see its details.
- **Compare screen:** two (or three) synchronized maps playing the same scenario and seed under different strategies, with metrics diverging live, plus a final results table.
- Playback is client-side from `/playback` at 60 fps. Every control must work; no placeholder buttons.

## 9. Performance targets (measure and report)
- Insertion dispatch decision: **p95 < 50 ms** with 20 riders and 100 open orders.
- Full simulated day (08:00–23:00, insertion): **< 60 s** on a laptop.
- Graph load from cache: < 5 s. Playback: smooth with 20 riders.

## 10. Testing (mandatory, run them, show results)
- **Routing:** my Dijkstra and A* equal NetworkX's on 200 random pairs; hand-checked 5-node graph; one-way edge respected; closed edges never used; unreachable handled.
- **Invariants (Hypothesis, many random seeds):** every order delivered or failed exactly once; never duplicated; capacity never exceeded; pickup before drop; time only moves forward; a rider is never in two places; completed orders stay completed after disruptions; offline riders get no new orders.
- **Determinism:** same scenario + seed + strategy gives an identical summary.
- **API:** TestClient against a test Postgres (compose profile).
- **Frontend:** Playwright smoke tests: Live loads; Play advances the clock; speed changes; Compare shows two maps; no console errors.
- **`bench.py`:** runs every scenario × strategy × 3 seeds, writes `docs/benchmarks.md` and JSON for `/api/benchmarks`.
- CI: GitHub Actions runs backend tests on every push.

## 11. Non-negotiable rules
1. No fake data shown as real: sample stores and orders are labelled SAMPLE; traffic is labelled SIMULATED.
2. No hard-coded metrics anywhere in the UI.
3. No straight lines presented as road routes.
4. Never call a solution "optimal" unless the solver proved it; distinguish optimal / feasible / time-limited / infeasible.
5. Report results honestly, including where my heuristic loses.
6. No paid APIs, no keys required for the core app.
7. Don't mark anything done if it's only scaffolded. Don't claim tests pass without running them.
8. Don't add features outside the scope list without asking. Ask before destructive operations.

## 12. How we work
- One phase at a time. At the end of each phase report: what was built, files changed, commands run, tests run and their output, measured performance where relevant, known limitations, and whether the phase is **genuinely complete**.
- Make sensible engineering decisions yourself; record meaningful trade-offs in `docs/decisions.md` (2–5 lines each).
- Keep the code readable enough that I can walk an interviewer through any file.

---

# PART C — MVP ACCEPTANCE CRITERIA
- [ ] `docker compose up` starts everything; the app works with no API keys.
- [ ] A full simulated day runs for all three strategies on all six scenarios.
- [ ] My Dijkstra/A* match NetworkX on 200 random pairs; all invariant and determinism tests pass in CI.
- [ ] Insertion p95 decision latency < 50 ms, measured and reported.
- [ ] `docs/benchmarks.md` shows greedy vs insertion vs OR-Tools with honest numbers.
- [ ] Live screen plays a full day smoothly; Compare screen shows strategies diverging on the same inputs.
- [ ] README explains the problem, algorithms, results and limitations well enough to present in an interview.
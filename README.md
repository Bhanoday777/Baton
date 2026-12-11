# Baton

A dispatch and routing simulator for 10-minute delivery in Bengaluru, built to compare dispatch strategies on identical
inputs.

> **Simulated data.** The road network is real (OpenStreetMap). Everything that happens on it is not: traffic is
> SIMULATED, and stores and orders are SAMPLE data. No real company's data or branding is involved.

## The problem

A quick-commerce store promises delivery in 10 minutes. Orders arrive continuously, each rider can carry several, and
for every new order something has to decide, in milliseconds, **which rider takes it and where it goes in their
route**. A poor choice does not just delay that order; it delays every order behind it.

Baton runs a full simulated day on the real road network and lets three strategies face the same orders:

| Strategy | Idea |
|---|---|
| `greedy` | Baseline. The nearest idle rider at the store takes the order, otherwise it queues. |
| `insertion` | My algorithm. Try the order in every position of every rider's route; take the cheapest that keeps everyone on time. |
| `ortools` | Reference. Every 60 s, re-plan all open orders with Google OR-Tools (1 s time limit). |

## Results

Mean over 6 scenarios × 3 seeds (54 runs), from `docs/benchmarks.md`:

| | greedy | insertion | ortools |
|---|---|---|---|
| **On-time %** (all runs) | 73.7 | **79.5** | 78.9 |
| Average delivery, min | 14.10 | 8.64 | 8.60 |
| Km ridden per day | 1738 | 1578 | 1577 |
| Median decision time, ms | 0.02 | 21.8 | 76.4 |

On-time % by scenario:

| Scenario | greedy | insertion | ortools |
|---|---|---|---|
| Normal day | 89.0 | 89.7 | 89.0 |
| Dinner rush | 63.6 | 76.5 | 76.4 |
| Rain | 59.7 | 66.3 | 65.9 |
| Rider dropout | 76.4 | 82.3 | 81.2 |
| Road closure | 82.4 | 84.6 | 83.6 |
| Store outage | 71.2 | 77.9 | 77.2 |

What this does and does not show:

- Insertion beats the baseline in every scenario, by little on a quiet day (0.7 points) and a lot under load
  (12.9 points at dinner rush).
- Insertion and OR-Tools are **effectively level**. Insertion averages 0.7 points higher, but loses 2 of 18
  head-to-head runs, and OR-Tools usually has slightly shorter delivery times.
- Decision times are not the same unit of work: insertion's is one new order, OR-Tools' is a whole re-plan.
- The best any strategy could do here is about 86.5% on time; the rest cannot be reached in 10 minutes even with a
  rider waiting at the store.
- The latency target (insertion p95 under 50 ms) is **met on a laptop on AC power**, without much room to spare: 45 ms
  in the worst scenario, measured one run at a time. The same code has measured up to 65 ms on slower occasions, so it
  depends on the machine's state. A full simulated day takes under 30 s (target 60 s).

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI["React UI<br/>Live · Compare · Benchmarks"]
    MAP["MapLibre + deck.gl<br/>playback only"]
  end
  subgraph API["FastAPI"]
    R["REST endpoints"]
    W["one background worker"]
  end
  subgraph Engine["engine/ (pure Python)"]
    G["graph.py<br/>OSM road network"]
    RT["routing.py<br/>Dijkstra, A*"]
    D["demand.py<br/>seeded orders"]
    SIM["simulator.py<br/>discrete-event loop"]
    DIS["dispatch/<br/>greedy · insertion · ortools"]
  end
  DB[("PostgreSQL + PostGIS")]
  OSM[/"cached GraphML"/]
  TILES[/"OpenFreeMap tiles"/]

  UI -- "POST /api/runs, poll" --> R
  R --> W --> SIM
  D --> SIM
  SIM <--> DIS
  DIS --> RT
  SIM --> RT --> G --> OSM
  SIM -- "orders, events, metrics, trajectories" --> DB
  DB --> R -- "playback JSON" --> MAP
  TILES --> MAP
```

The browser never routes or dispatches. It replays what the backend computed.

## Algorithms

Full explanation: [`docs/algorithms.md`](docs/algorithms.md).

| | What | Cost per call |
|---|---|---|
| Dijkstra / A* | My implementation. A* uses straight-line distance ÷ fastest speed, which never overestimates | `O((n+m) log n)`; A* expands about a third of the nodes |
| Greedy | Nearest idle rider | `O(R)` |
| Insertion | Cheapest insertion with a lateness penalty | `O(R·k³)` for `R` riders with `k` stops each |
| OR-Tools | Pickup-and-delivery with capacities and soft time windows | Bounded by a 1 s limit; never claimed optimal |

## Run it

Needs Docker. No API keys.

```bash
cp .env.example .env
docker compose build
docker compose run --rm api python -m engine.graph --download   # once: caches the road network (needs internet)
docker compose up
```

Open http://localhost:5173. API docs are at http://localhost:8000/docs. If port 5432 is taken, change `POSTGRES_PORT`
in `.env`.

On Windows the dev server in Docker does not notice file edits; run `docker compose restart web` after changing the
frontend.

### The app

- **Live:** pick a scenario, strategy and seed, press *Run simulation*, then Play (1×/10×/60×) or drag the timeline.
  Click a rider to follow it; click an order or a feed row for details.
- **Play 60-second demo:** a scripted dinner rush with a road closure, rider dropout and store outage
  ([talk track](docs/demo.md)).
- **Compare:** two or three strategies on the same orders, on synchronized maps, with a results table.
- **Benchmarks:** the last `bench.py` results.

### Without Docker for the engine

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m engine.graph --download
python -m engine.run --scenario dinner_rush --strategy insertion --seed 42
python bench.py                                        # reproduces docs/benchmarks.md (takes a while)
```

### Optional: ops copilot

Ask "why did on-time drop at 7 pm?" about a finished run. An LLM may only read that run's events and metrics through
three validated tools, and an answer is shown only if every row it cites is one it actually retrieved. **Off by
default**; the app is complete without it. Setup: [`docs/copilot.md`](docs/copilot.md).

## API

```
GET  /api/health                  GET  /api/runs/{id}            status + summary
GET  /api/network/info            GET  /api/runs/{id}/playback   trips, events, metrics
GET  /api/network/roads           POST /api/compare              same inputs, several strategies
GET  /api/scenarios               GET  /api/benchmarks
POST /api/runs {scenario, strategy, seed}
GET  /api/copilot                 POST /api/runs/{id}/ask        optional, off by default
```

## Tests

```bash
docker compose --profile test up -d --wait db-test    # throwaway PostGIS on :5434
cd backend && python -m pytest -q                     # takes several minutes
cd ../frontend && npm install && npx playwright install chromium && npm run test:e2e   # needs the app running
```

- **Routing:** my Dijkstra and A* match NetworkX on 200 random pairs of the real network; one-way, closed and
  unreachable cases.
- **Invariants (Hypothesis, random seeds):** every order delivered or failed exactly once, capacity never exceeded,
  pickup before drop, time only moves forward, offline riders get nothing new.
- **Determinism:** same scenario + seed + strategy gives an identical summary.
- **API and database:** against a real PostGIS.
- **Browser:** Playwright smoke tests, failing on any console error.

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the backend tests and the frontend build on
every push. The browser tests are run locally.

## Limitations

- Traffic is a fixed table of hourly multipliers. No randomness, no congestion caused by the riders themselves.
- Demand comes from four hand-set zones around three SAMPLE stores; it is not fitted to any real data.
- Riders never reposition ahead of demand, and orders are never refused or batched at the store.
- Insertion never revisits earlier assignments.
- OR-Tools runs once a minute under a 1 s limit, so it is a reference point, not an optimal bound.
- Runs execute one at a time in the API process; a restart drops queued runs.
- The map does not highlight closed roads, and a followed rider's stops are shown in the order actually driven.

## Future work

- Fit demand and travel times to public data, and add random travel-time noise.
- Re-optimise inside insertion (move or swap already-assigned orders).
- Idle-rider repositioning towards predicted demand.
- Move the hot path of the insertion replay out of pure Python to get comfortable latency headroom.
- Draw closures on the map; run the browser tests in CI.

## Documents

[Algorithms](docs/algorithms.md) · [Decisions and trade-offs](docs/decisions.md) · [Benchmarks](docs/benchmarks.md) ·
[Architecture notes](docs/architecture.md) · [Demo script](docs/demo.md) · [Ops copilot](docs/copilot.md) · [Data attribution](docs/attribution.md)

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Tiles by
[OpenFreeMap](https://openfreemap.org), © [OpenMapTiles](https://openmaptiles.org).

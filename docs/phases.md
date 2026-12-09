# Baton — phase prompts (paste one at a time)


Planned timeline: **Week 1 = Phases 1–2, Week 2 = Phases 3–4, Week 3 = Phases 5–6.**

### Phase 1 — Foundation + road network + routing
> Read CLAUDE.md. Do Phase 1: set up the repo layout, Docker Compose (PostGIS + FastAPI + Vite app), `.env.example`, `/api/health`, and the web app showing health status. Implement `engine/graph.py` (download the bbox once, cache to GraphML, speeds, largest SCC, snapping, hour-bucket weights) and `engine/routing.py` (my Dijkstra and A* with an admissible heuristic, store-tree precompute, LRU cache, edge geometry). Add `GET /api/network/info`. Write the routing tests (vs NetworkX on 200 random pairs, toy graph, one-way, closed edge, unreachable) and a micro-benchmark of Dijkstra vs A* (node expansions and ms). Run everything and report.

### Phase 2 — Demand + simulator + greedy
> Do Phase 2: `demand.py` (seeded Poisson by zone × hour), `scenarios.py` with YAML for normal, dinner_rush, rain, store_outage, rider_dropout, road_closure, `simulator.py` (discrete-event loop, rider states, edge-level trajectories, per-minute metric snapshots), `metrics.py`, and the `greedy` dispatcher behind the `Dispatcher` interface. Add a CLI `python -m engine.run --scenario normal --strategy greedy --seed 42` that prints the summary. Write the Hypothesis invariant tests and the determinism test. Run them and report the summary for normal and dinner_rush.

### Phase 3 — Insertion heuristic + OR-Tools reference
> Do Phase 3: implement `dispatch/insertion.py` exactly as specified (feasibility checks, cost with lateness penalty, at-risk marking, latency recording) and `dispatch/ortools_pdp.py` (periodic re-solve, 1 s limit, honest solver status). Extend the invariant tests to all strategies. Write `bench.py` (scenarios × strategies × 3 seeds) producing `docs/benchmarks.md`. Measure insertion decision latency p50/p95 against the 50 ms target and full-day runtime. Report the table as-is, including any cases where insertion loses.

### Phase 4 — Persistence + API
> Do Phase 4: SQLAlchemy models + Alembic migrations for the tables in §6, background-task run execution, and all endpoints in §7 including `/playback` (trips as `[lon, lat, t]` arrays, events, metric series, stores) and `/compare`. API tests against the test database. Show an example `/playback` payload size for a full day and keep it reasonable (compress or downsample if needed, and explain).

### Phase 5 — Live and Compare screens
> Do Phase 5: build the frontend exactly per §8. MapLibre + deck.gl with a custom dark graphite style on OpenFreeMap tiles, congestion-coloured roads, stores, orders, riders with per-rider TripsLayer trails, follow-cam on click, KPI strip, dispatch feed, timeline scrubber with a demand histogram, play/pause and 1×/10×/60×. Then the Compare screen (synchronized maps + results table) and a Benchmarks page reading `/api/benchmarks`. All numbers come from the API. Add the Playwright smoke tests and run them.

### Phase 6 — Polish, docs, demo (+ optional AI)
> Do Phase 6: CI workflow, README (problem, architecture diagram, algorithms and complexity, simulated-traffic disclaimer, benchmark table, how to run, tests, limitations, future work), `docs/algorithms.md` explaining A*, insertion and the OR-Tools model, data attribution (OSM, OpenFreeMap). Create a scripted 60-second demo scenario. **Only if everything above is complete:** add an optional "Ops copilot" panel where a question like "why did on-time drop at 7 pm?" is answered by an LLM (Ollama or Gemini free tier) that may only query the events/metrics tables through validated tools and must cite the rows it used. The app must work fully with this switched off.
# Architecture (Phase 1)

```
frontend (Vite/React)  --/api-->  FastAPI (app/)  -->  engine/ (graph.py, routing.py)
                                      |                      |
                                  PostGIS (db)         data/*.graphml (cache)
```
The frontend only displays what the backend computes.

## Phase 2: engine data flow

```
scenarios/*.yaml --> scenarios.py (pydantic validation) --+
                                                          v
graph.py (cached CSR) --> demand.py (seeded Poisson) --> orders --> simulator.py (heapq events) --> SimResult
                              routing.py Router (A*, LRU, closures) ^        |   dispatch/ (greedy ...)       |
                                                                            +-> metrics.py                    +-> events, per-minute snapshots,
                                                                                                                  edge-level [lon,lat,t] trajectories
```
CLI: `python -m engine.run --scenario normal --strategy greedy --seed 42`. Orders are generated once per (scenario, seed),
independent of strategy, so strategies are compared on identical inputs.

## Phase 4: persistence and API

```
POST /api/runs ---> simulation_runs (queued) ---> runner.py (one worker thread) ---> engine.run_scenario
      |  202 {run_id}                                                                     |
      v                                                                                   v
client polls GET /api/runs/{id}                      repository.save_result (one transaction): orders, events,
GET /api/runs/{id}/playback <--- repository.load_playback <--- metric_snapshots, stores, trajectory blob, summary
```
`app/api/` holds the routes, `app/db/repository.py` is the only place that talks SQL, `migrations/` holds the schema.

## Phase 5: web UI

```
/api/scenarios, /api/runs, /api/compare ----> pages/ (Live, Compare, Benchmarks)
/api/runs/{id}/playback --> lib/timeline.ts ("what happened by time t?") --> components/ (KPIs, feed, cards)
/api/network/roads -------------------------> map/layers.ts (deck.gl) <-- lib/clock.ts (animation frames)
OpenFreeMap tiles --------------------------> map/style.ts (MapLibre basemap)
```
No routing or dispatch logic in the browser: it interpolates positions between recorded `[lon, lat, t]` waypoints.

## Phase 6: optional ops copilot

```
question --> POST /api/runs/{id}/ask --> copilot/agent.py <--> copilot/llm.py (Ollama or Gemini)
                                              |
                                        copilot/tools.py (validated) --> repository: events, metric_snapshots only
                                              |
                          answer shown only if every cited row id was returned by a tool
```

# Decisions

## D1. Own CSR graph for routing; NetworkX only as oracle
OSMnx loads a NetworkX MultiDiGraph, which is slow to iterate in pure Python. `RoadGraph` flattens it to CSR lists
(`indptr`, `adj_to`, per-edge length/class/geometry) and per-hour weight lists cached by `(hour, scale)`. NetworkX is used
only to download/persist the graph and as the test oracle (`RoadGraph.to_networkx`).

## D2. Largest *strongly* connected component
One-ways make weak connectivity insufficient: a node can be enterable but not leavable. Keeping the largest SCC guarantees
any snapped node can reach any other. Dropped counts are logged and stored in `data/bengaluru_drive.meta.json`
(Phase 1 run: 376 of 18,067 nodes and 551 of 45,098 edges dropped).

## D3. A* heuristic is admissible and consistent
h(v) = haversine(v, dst) / max_speed, with max_speed = max over edges of length/weight for the active hour bucket.
Any path is at least the straight-line distance and no edge is faster than max_speed, so h never overestimates;
h(u) <= h(v) + w(u,v) follows from the triangle inequality, so nodes are final when first popped (no re-opening).
Closing edges only increases true costs, so the heuristic stays admissible. The divisor is per weighting (hour/scale),
so peak-hour congestion makes it tighter, not looser.

## D4. Cache keys
Route LRU key is `(u, v, hour, closure_version)`; store trees use `(store_node, hour, closure_version)`. Any closure change
bumps the version, so stale routes cannot be served. Scenario speed scale is fixed per `Router` instance.

## D5. `weight` is a per-edge list, closures are edge-index sets
Algorithms take a plain weight list and an optional set of closed edge indices, so they work on toy graphs, any hour and
any scenario without knowing about traffic.

## D6. Hour buckets are the hour of day (0-23)
Multipliers (SIMULATED): 08-10 x1.3 all roads; 10-17 x1.0; 17-21 x1.6 primary/secondary, x1.3 others; 21-23 x1.1;
otherwise x1.0. "Primary/secondary" includes trunk/motorway classes (none matter in the bbox).

## D7. Python versions
Docker image: Python 3.12. Local dev venv: Python 3.13 (3.14 wheels for the geo stack are not assumed).

## D8. Simulated time is seconds since midnight; one leg = one heap event
A rider is stationary or walking a `Leg` (timed node list). Each leg ends with one event whose handler just calls
`_advance`, which reads the rider's plan. If the world changes mid-leg (hour change, closure, new plan) the leg is cut at
the *next node* (a rider finishes the road segment they are on), the old event is invalidated by bumping `rider.epoch`, and
a RIDER_REROUTE event re-plans from that node with the new weights. Edge time uses the weights of the hour in which the
leg was (re)started; HOUR_CHANGE forces a re-start, so an edge straddling a boundary uses the old hour (documented
approximation).

## D9. Deterministic summary vs wall-clock latency
`summary` contains only quantities derived from simulated events, so the same scenario + seed + strategy is byte-identical
(tested). Decision latency is wall-clock and lives in `SimResult.latency`, never in the summary. Event ordering is
(time, type priority, insertion sequence); disruption randomness (dropout picks) uses its own seeded generator.

## D10. Demand zones are ~1 km wide
A 10-minute promise with prep 90-150 s, 60 s hand-over and 14-22 km/h two-wheeler speeds leaves roughly 7 minutes of
riding, i.e. ~1-1.5 km. Wider zones made ~17% of orders impossible for any strategy. Every run reports
`infeasible_best_case`: orders that miss the promise even with a rider already waiting at the store. Strategies cannot be
blamed for those. Normal day: 94% of orders are feasible.

## D11. Delivery time = hand-over time
`delivered_at` = arrival + 60 s service. This is stricter than "arrival" and is applied identically to every strategy.
On-time % is `on_time / all orders`; failed orders count as not on time and are reported separately.

## D12. Greedy rule
"Nearest idle rider at the order's store": only riders homed at that store, one order per trip, no batching. Fallback: if
no rider of that store is online (all dropped out) any idle rider may serve it, otherwise orders strand for the whole
drain window. Hypothesis found this while testing a 2-rider fleet. Default fleet split follows demand (50/25/25) rather
than an even split, so greedy is not handicapped by a mis-sized fleet.

## D13. Disruption semantics
- store_outage: affects *new* orders only; they are re-homed to the open store with the shortest travel time. Orders
  already placed keep their store. Riders of the dark store stay available to dispatchers that may use them.
- rider_dropout: the seed picks the riders; unpicked orders go back to the queue, orders already in the bag are still
  delivered, then the rider goes offline. At least one rider always stays online.
- road_closure: closes edges of chosen road classes near a point for a window. Routes cached under the old closure set can
  never be served again (closure version in the cache key). Orders whose customer becomes unreachable fail
  (`unreachable`). Traffic `speed_scale` (rain) is whole-run because the Router fixes it per instance.

## D14. Dispatcher contract
`on_order` returns an `Assignment` (the rider's full new remaining plan) or None to queue (the brief's signature says
`Assignment`; None is how "queue it" is expressed). The simulator validates every plan (pickup before drop, capacity, bag
orders keep their drop, in-progress stop stays first) and raises `InvalidAssignment` on a dispatcher bug rather than
silently repairing it. A `ChaosDispatcher` test double exercises multi-stop plans and re-plans before `insertion` exists.

## D15. A shared travel-time oracle (`dispatch/travel.py`)
A cold A* query costs ~10 ms on the full network, so insertion (hundreds of pair costs per decision) could not meet 50 ms
with per-pair A*. Every new pair involves the new order's store S or customer C, so we resolve them in bulk: full forward and
reverse Dijkstra trees per store per hour (S -> x, x -> S) and two *bounded* searches around C (radius 15 min of travel,
stopping early once every plan stop is found). Same weights as the simulator, so values are exact; pairs farther than the
radius are `inf` and that insertion is skipped (a stop > 15 min from the customer cannot keep a 10-minute promise).
Cached per (hour bucket, closure version). Tests compare it to plain Dijkstra, including after a road closure.

## D16. Insertion: objective, feasibility, tie-breaks
cost = added riding time + LAMBDA x added lateness over all orders on the route, LAMBDA = 5. A candidate is *feasible* when
added lateness is 0 (the new order is on time and no on-time order is pushed late). Feasible candidates always beat
infeasible ones; among infeasible ones the cost (i.e. least-late) decides and the order is flagged `at_risk`. Ties break on
(rider id, i, j) so runs are deterministic. LAMBDA only ranks infeasible options; it was not tuned on the benchmark.
Estimates use the decision-time hour bucket for the whole plan, and the trip home is not costed.
Complexity is O(R k^3) replay work per decision (R riders, k stops per plan); the brief's O(R k^2) needs slack bookkeeping
that works for feasibility but not for summed lateness. k stays small, and latency is measured by open-order count.

## D17. `prepare()` hook, outside decision latency
Dispatchers may define `prepare(state)`; the simulator calls it at the start, every HOUR_CHANGE and after every disruption and
records its wall time separately. Insertion/OR-Tools use it to build the store trees for the new hour and warm plan legs. It is
exactly the "precompute store trees per hour bucket" speed-up from the brief, but it is excluded from `on_order` latency, so
the benchmark reports its total per run next to the latency table.

## D18. OR-Tools model and search settings
Pickup-and-delivery with a capacity dimension (initial load = current bag), a time dimension (pickups wait for prep, drops take
service time), SOFT deadlines (lateness costs LAMBDA per second, the same objective as insertion) so overload still yields a
plan, and a huge penalty for dropping an order. Bag drops are pinned to their rider, in-progress stops stay first, current plans
are the warm start. Orders wait in the queue for the next solve (`on_order` returns None), as the brief specifies a 60 s
periodic re-solve; this batching delay is part of what the benchmark measures. A solve is skipped if the last one ran < 60 s ago.
Search: PARALLEL_CHEAPEST_INSERTION + GREEDY_DESCENT under a 1 s limit. We first used guided local search (the usual "spend the
whole budget" setting): every solve ended on the time limit, a normal day took ~11 minutes of wall time, and results depended on
CPU speed (not deterministic). Greedy descent ends at its own local optimum, is deterministic unless a solve is cut off by the
limit (counted in the report), and is several times faster. Measured on `normal`, seed 42 (one run each, real network):
guided local search 88.45% on-time in 679 s of wall time; greedy descent 88.71% on-time in 154 s. Single seed, so the 0.26 pp
difference is noise, not a win. In the synthetic-grid A/B (6 riders, 1.5x demand) all three searches gave identical results.

## D19. Honest solver status
Each solve is classified from OR-Tools' own routing status: `optimal` only if it reports ROUTING_OPTIMAL (the routing solver
essentially never does), `feasible` = solution found and search ended at a local optimum (not a proof), `time_limited` = cut off
by the limit, `no_solution` = nothing found (plans stay unchanged, orders keep waiting). Counts are in the benchmark.

## D20. Benchmark methodology
`bench.py` runs all scenarios x strategies x 3 seeds in a process pool (resumable via `backend/bench_runs.jsonl`). Parallel runs
distort wall-clock numbers, so the latency and runtime headline comes from a separate serial pass of insertion. Insertion latency
is also broken down by open-order count at decision time, to test the "20 riders, 100 open orders" target directly.

## D21. One background worker thread, no task queue
`POST /api/runs` inserts a `queued` row, hands the id to a single-thread executor and returns 202. One run at a time is
deliberate: concurrent pure-Python simulations would compete for the GIL and inflate the decision latencies we report
(FastAPI's `BackgroundTasks` would run them concurrently). Cost: the queue lives in memory, so after a restart unfinished runs
are marked `failed`, and this only works with one API process. Celery/Redis are out of scope.

## D22. What goes in which table
Orders, events and metric snapshots are rows (queryable, e.g. by `(run_id, t)`); rider trajectories (~46k points a day) are one
gzipped JSON blob on the run row, loaded only for playback. A result is written in one transaction, so a `done` run is always
complete. `scenarios` is versioned by a hash of the config: editing a YAML does not rewrite what old runs ran with. `stores` rows
hold the snapped location; `simulation_runs.store_ids` maps the engine's store index (used in events) to table ids.

## D23. Playback payload: gzip, no downsampling
Measured through the API, full day, insertion, seed 42: `normal` 2.28 MB JSON -> 0.42 MB gzipped (trips 0.30, events 0.07,
orders 0.03, metrics 0.02); `dinner_rush` 2.54 MB -> 0.47 MB. That is one image's worth of data, so no waypoint is dropped:
downsampling would cut corners and draw riders off the road. Coordinates are rounded to 5 decimals (~1 m) and times to 0.1 s.
If it ever grows, the next step would be delta-encoding the trip arrays, which keeps every point.

## D24. API errors
404 unknown scenario/run (only names from `scenarios/` are accepted, never paths), 409 playback of an unfinished or failed
run (with the run's error), 422 invalid body, 503 database or road network missing. The API starts without a database.

## D25. A separate, disposable test database
Compose profile `test` runs a second PostGIS on tmpfs (port 5434). Tests run the real migrations down and up, truncate between
tests, and refuse any database not ending in `_test`. A test compares the models with the migrated schema so they cannot drift.
API tests use a synthetic grid and a one-hour scenario, so they take seconds.

## D26. OR-Tools matrix build only searches around new customers
Under `road_closure` backlogs (100+ open orders) whole decisions took up to 3.9 s although the solver kept its 1 s limit.
Profiling showed the time in the travel matrix: customers were linked in node-id order, so each *old* customer ran its own
graph search just to reach each *new* one (~200 searches per solve). `TravelTimes.link_all` now searches from and into the new
customers only, and uses one forward search per customer on a cold cache. Measured on `road_closure` seed 1 up to 21:30,
before -> after: solves over 1.2 s 45 -> 5 of 527; p95 1546 -> 1112 ms; max 3930 -> 2440 ms (the one cold solve when the
closure lifts). Travel times are unchanged, only how many searches compute them.

## D27. Latency stress test (`bench_stress.py`)
The benchmark rarely has 100 open orders, so `bench_stress.py` builds that state: 20 riders with 5 orders each (8-stop
plans), 19:30 dinner traffic, 300 decisions per seed, seeds 1-3, one process. It excludes `prepare()` like every latency
figure here (D17). Measured twice on 2026-12-10 with identical inputs: worst p95 29.9 ms, later 39.4 ms; worst single
decision 61 ms. Both meet p95 < 50 ms.

## D28. `road_closure` moved so it no longer traps a store
The circle was centred on the Koramangala store and closed its only usable way in: riders could leave but the store was
reachable from just 2 of 17,691 nodes, so its orders waited until 21:00 under every strategy. The centre is now 400 m west
(23 segments closed; 85 of 108 Koramangala deliveries in the window detour by more than 30 s, +130 s on average), and a test
requires every store to stay reachable both ways in every scenario. All `road_closure` results were re-run; mean on-time went
greedy 74.5 -> 82.4, insertion 76.4 -> 84.6, OR-Tools 67.9 -> 83.6. D26's timings were measured on the old closure.

## D29. `/api/network/roads` added for the congestion map
The brief wants roads coloured by congestion, and the frontend must not own traffic logic. The backend sends road shapes
once (~1.9 MB, ~every street once) plus its 24 hourly multipliers; the browser only picks a colour. Closed roads are not
drawn differently yet: a closure shows in the dispatch feed and on the timeline.

## D30. The playback clock lives outside React
Map layers are pushed to deck.gl on every animation frame; text panels subscribe at no more than ~8 updates per second.
Re-rendering the React tree at 60 fps would spend the frame budget on panels nobody can read that fast.

## D31. 1×/10×/60× are simulated seconds per real second
The literal reading. A 15-hour day takes 15 minutes at 60×, so the timeline scrubber is how you jump to the dinner peak.

## D32. A rider's "plan" in the UI is what was actually driven
Playback has no snapshot of the dispatcher's intended plan at each moment, so the follow view lists the rider's current
orders in the order they were later served, labelled "as driven". A later re-plan can differ from what was intended then.

## D33. The demo is a scenario plus a player that stops after one simulated hour
At 60x one hour is 60 seconds. The simulation itself runs on until the last late order is delivered (well past 20:00),
so the player pauses rather than the scenario being bent to end on time. `demo` is excluded from the benchmarks.

## D34. CI downloads the road network once and caches it
The 200-pair routing test needs the real network, which is not committed. CI caches it and sets
`BATON_REQUIRE_GRAPH=1` and `TEST_DATABASE_URL`, so a missing graph or database fails instead of skipping.
Browser tests are not in CI: they need the whole stack and several minutes of real simulations.

## D35. Copilot: citations are enforced by the server, not requested in the prompt
The model gets three read-only tools with validated arguments (no SQL, no choice of run). An answer that cites nothing,
or cites a row no tool returned, is discarded after one retry. This guarantees the rows are real, not that the model
reasoned correctly from them, so the UI shows the rows for the reader to check.

## D36. Copilot without an SDK, off by default
Ollama and Gemini are each one HTTP call, so `httpx` is enough and no provider library is installed. With
`BATON_COPILOT` unset the endpoint returns 503 and the panel is not rendered.

## Open: the full-day latency target depends on how fast the laptop is running
Insertion p95 in the serial pass was at most 37.6 ms on 2026-12-09, but 33-65 ms on 2026-12-10 (5 of 6 scenarios above the
50 ms target), with unchanged insertion code. A control re-run of `normal` measured p95 57 ms against 32 ms earlier for the
same work, so the machine is the variable; the cause (thermal or power management) is not confirmed. `docs/benchmarks.md`
shows the latest measurement. Treat the target as met with little headroom, not comfortably.

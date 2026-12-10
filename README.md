# Baton

Live dispatch and routing simulator for 10-minute quick-commerce delivery in Bengaluru, comparing dispatch strategies
(`greedy`, `insertion`, `ortools`) on identical inputs. Road network: OpenStreetMap. Traffic is SIMULATED; stores and
orders are SAMPLE data. See `CLAUDE.md` for the full brief and `docs/` for design notes.

**Status: Phases 1-5 done (engine, three strategies, benchmarks, persistence, API and web UI). CI and final docs (Phase 6) are next.**

## Run
```
cp .env.example .env
docker compose up --build          # db + api (:8000) + web (:5173)
```
Cache the road network once (needs internet, then never again):
```
cd backend && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # or inside the api container
python -m engine.graph --download
```
The API container applies database migrations on start (`alembic upgrade head`).

## The app
Open http://localhost:5173.
- **Live:** pick a scenario, strategy and seed, press *Run simulation*, then Play (1×/10×/60×; at 60× a day takes 15
  minutes, so drag the timeline to jump). Click a rider to follow it and see its next stops; click an order or a feed
  row for details.
- **Compare:** two or three strategies on the same orders, on synchronized maps, with an on-time chart and results table.
- **Benchmarks:** the results of the last `bench.py` run, as served by `/api/benchmarks`.

The basemap is fetched from OpenFreeMap. Without internet the roads, stores and riders still draw.

## API
Interactive docs: http://localhost:8000/docs
```
curl -X POST localhost:8000/api/runs -H "Content-Type: application/json" \
     -d '{"scenario":"normal","strategy":"insertion","seed":42}'     # -> {"run_id": 1}
curl localhost:8000/api/runs/1                                        # poll until status is "done"
curl --compressed localhost:8000/api/runs/1/playback                  # ~2.3 MB JSON, ~0.4 MB gzipped
```
Also: `/api/health`, `/api/network/info`, `/api/network/roads`, `/api/scenarios`, `POST /api/compare`, `/api/benchmarks`.

## Tests
```
docker compose --profile test up -d --wait db-test    # throwaway PostGIS on :5434
cd backend && python -m pytest -q
```
Without the test database the API/database tests are skipped (set `TEST_DATABASE_URL` to make that a failure).
Routing micro-benchmark: `python bench_routing.py`.

Browser smoke tests (need the API running: `docker compose up -d db api`):
```
cd frontend && npm install && npx playwright install chromium && npm run test:e2e
```

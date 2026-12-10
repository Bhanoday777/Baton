# Baton

Live dispatch and routing simulator for 10-minute quick-commerce delivery in Bengaluru, comparing dispatch strategies
(`greedy`, `insertion`, `ortools`) on identical inputs. Road network: OpenStreetMap. Traffic is SIMULATED; stores and
orders are SAMPLE data. See `CLAUDE.md` for the full brief and `docs/` for design notes.

**Status: Phases 1-4 done (engine, three strategies, benchmarks, persistence and API). The Live/Compare screens are next.**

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

## API
Interactive docs: http://localhost:8000/docs
```
curl -X POST localhost:8000/api/runs -H "Content-Type: application/json" \
     -d '{"scenario":"normal","strategy":"insertion","seed":42}'     # -> {"run_id": 1}
curl localhost:8000/api/runs/1                                        # poll until status is "done"
curl --compressed localhost:8000/api/runs/1/playback                  # ~2.3 MB JSON, ~0.4 MB gzipped
```
Also: `/api/health`, `/api/network/info`, `/api/scenarios`, `POST /api/compare`, `/api/benchmarks`.

## Tests
```
docker compose --profile test up -d --wait db-test    # throwaway PostGIS on :5434
cd backend && python -m pytest -q
```
Without the test database the API/database tests are skipped (set `TEST_DATABASE_URL` to make that a failure).
Routing micro-benchmark: `python bench_routing.py`.

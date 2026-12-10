"""The schema (§6 of the brief): migrations, indexes, and what a run leaves in the tables."""
import gzip
import json

from sqlalchemy import text

from tests.db_fixtures import wait_for


def test_migration_matches_models(migrated_db):
    """If someone edits a model without writing a migration, this fails."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from app.db.models import Base, include_object

    eng = create_engine(migrated_db)
    with eng.connect() as c:
        ctx = MigrationContext.configure(c, opts={"include_object": include_object})
        assert compare_metadata(ctx, Base.metadata) == []
    eng.dispose()


def test_indexes_exist(migrated_db):
    from sqlalchemy import create_engine

    eng = create_engine(migrated_db)
    with eng.connect() as c:
        defs = {r[0]: r[1] for r in c.execute(text(
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"))}
    eng.dispose()
    assert "USING gist (geom)" in defs["ix_stores_geom"]
    assert "USING gist (customer_geom)" in defs["ix_orders_customer_geom"]
    assert "(run_id, t)" in defs["ix_events_run_t"]


def test_run_is_persisted_to_tables(api, grid):
    from app.db.session import get_engine

    run_id = api.post("/api/runs", json={"scenario": "mini", "strategy": "greedy", "seed": 7}).json()["run_id"]
    total = wait_for(api, run_id)["summary"]["orders"]["total"]
    with get_engine().connect() as c:
        q = lambda sql: c.execute(text(sql), {"r": run_id}).scalar()
        assert q("SELECT count(*) FROM orders WHERE run_id = :r") == total > 0
        assert q("SELECT count(*) FROM events WHERE run_id = :r") > total
        assert q("SELECT count(*) FROM metric_snapshots WHERE run_id = :r") >= 60
        # real PostGIS geometry, inside the bbox
        assert q("SELECT bool_and(ST_SRID(customer_geom) = 4326 AND ST_Within(customer_geom, "
                 "ST_MakeEnvelope(77.58, 12.89, 77.69, 13.00, 4326))) FROM orders WHERE run_id = :r")
        assert q("SELECT count(*) FROM orders o JOIN stores s ON s.id = o.store_id WHERE o.run_id = :r") == total
        # trajectories: ONE compressed blob on the run row, not a row per point
        blob = q("SELECT trajectories_gz FROM simulation_runs WHERE id = :r")
    trips = json.loads(gzip.decompress(bytes(blob)))
    assert len(trips) == 6


def test_stores_and_scenario_are_not_duplicated(api):
    from app.db.session import get_engine

    for seed in (1, 2):
        wait_for(api, api.post("/api/runs", json={"scenario": "mini", "strategy": "greedy", "seed": seed}).json()["run_id"])
    with get_engine().connect() as c:
        assert c.execute(text("SELECT count(*) FROM stores")).scalar() == 3
        assert c.execute(text("SELECT count(*) FROM scenarios")).scalar() == 1


def test_runs_interrupted_by_a_restart_are_marked_failed(api, monkeypatch):
    from fastapi.testclient import TestClient

    from app import runner
    from app.main import app

    monkeypatch.setattr(runner, "submit", lambda run_id: None)       # simulate: process died before running it
    run_id = api.post("/api/runs", json={"scenario": "mini", "strategy": "greedy", "seed": 1}).json()["run_id"]
    assert api.get(f"/api/runs/{run_id}").json()["status"] == "queued"
    with TestClient(app) as restarted:
        body = restarted.get(f"/api/runs/{run_id}").json()
    assert body["status"] == "failed" and "restart" in body["error"]

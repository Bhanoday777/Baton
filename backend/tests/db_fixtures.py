"""Fixtures for tests that need the test database (compose profile "test").

    docker compose --profile test up -d --wait db-test

The database is wiped, so its name must end in "_test". If TEST_DATABASE_URL is
not set and nothing listens on the default port, the tests are skipped; if it IS
set (CI), an unreachable database is a failure, never a silent skip.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.helpers import random_grid

DEFAULT_URL = "postgresql+psycopg://baton:baton_test@127.0.0.1:5434/baton_test"
BACKEND = Path(__file__).resolve().parents[1]

MINI_SCENARIO = """\
name: mini
description: one hour on the synthetic test grid
start: "17:00"
end: "18:00"
fleet: {riders: 6, capacity: 3}
"""


@pytest.fixture(scope="session")
def db_url():
    explicit = os.environ.get("TEST_DATABASE_URL")
    url = explicit or DEFAULT_URL
    assert make_url(url).database.endswith("_test"), "refusing to wipe a database whose name does not end in _test"
    try:
        eng = create_engine(url, connect_args={"connect_timeout": 3})
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
        eng.dispose()
    except Exception as exc:
        msg = f"test database unreachable ({type(exc).__name__}); run: docker compose --profile test up -d --wait db-test"
        if explicit:
            pytest.fail(msg)
        pytest.skip(msg)
    return url


@pytest.fixture(scope="session")
def migrated_db(db_url):
    """Run the real Alembic migrations from scratch (down then up, so both directions are exercised)."""
    from alembic import command
    from alembic.config import Config

    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = db_url
    try:
        cfg = Config(str(BACKEND / "alembic.ini"))
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
    finally:
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
    return db_url


@pytest.fixture(scope="session")
def grid():
    return random_grid()


@pytest.fixture
def api(migrated_db, grid, monkeypatch, tmp_path):
    """TestClient over an empty test database, the synthetic grid and a one-hour scenario."""
    import engine.scenarios
    from app import runner
    from app.db.session import get_engine
    from app.main import app

    (tmp_path / "mini.yaml").write_text(MINI_SCENARIO, encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL", migrated_db)
    monkeypatch.setattr(engine.scenarios, "scenario_dir", lambda: tmp_path)
    monkeypatch.setattr(runner, "get_graph", lambda: grid)
    monkeypatch.setattr(runner, "graph_available", lambda: True)
    with get_engine().begin() as c:
        c.execute(text("TRUNCATE simulation_runs, orders, events, metric_snapshots, scenarios, stores "
                       "RESTART IDENTITY CASCADE"))
    with TestClient(app) as client:
        yield client
        runner.wait_idle()          # never let a background run outlive its test's monkeypatches


def wait_for(client, run_id: int, timeout: float = 60.0) -> dict:
    """Poll like a real client until the run leaves queued/running."""
    end = time.time() + timeout
    while time.time() < end:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish in {timeout}s")

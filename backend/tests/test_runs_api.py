"""API tests (§7) against the test database."""
import json

import pytest

from app.schemas.runs import Playback
from engine.run import run_scenario
from engine.scenarios import load_scenario
from tests.db_fixtures import wait_for

REQ = {"scenario": "mini", "strategy": "greedy", "seed": 7}


def start(api, **over) -> int:
    r = api.post("/api/runs", json={**REQ, **over})
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


# ---------------------------------------------------------------- scenarios
def test_list_scenarios(api):
    body = api.get("/api/scenarios").json()
    assert body["strategies"] == ["greedy", "insertion", "ortools"]
    [s] = body["scenarios"]
    assert s["name"] == "mini" and s["description"]
    assert (s["start"], s["end"], s["riders"], s["capacity"]) == (17 * 3600, 18 * 3600, 6, 3)
    assert s["disruptions"] == []
    assert s["speed_scale"] == 1.0


# ---------------------------------------------------------------- runs
def test_run_completes_with_the_engine_summary(api, grid):
    body = wait_for(api, start(api))
    assert body["status"] == "done" and body["error"] is None
    assert (body["scenario"], body["strategy"], body["seed"]) == ("mini", "greedy", 7)
    direct = run_scenario(grid, load_scenario("mini"), "greedy", 7)
    assert body["summary"] == json.loads(json.dumps(direct.summary))     # nothing lost or altered in the DB
    assert body["latency"]["on_order"]["count"] == body["summary"]["orders"]["total"]
    assert body["wall_seconds"] > 0
    assert body["created_at"] <= body["started_at"] <= body["finished_at"]


@pytest.mark.parametrize("strategy", ["insertion", "ortools"])
def test_other_strategies_run_through_the_api(api, strategy):
    body = wait_for(api, start(api, strategy=strategy))
    assert body["status"] == "done", body["error"]
    assert body["summary"]["strategy"] == strategy
    if strategy == "ortools":
        assert body["dispatcher"]["solves"] > 0


@pytest.mark.parametrize("bad, code", [
    ({"scenario": "nope"}, 404),
    ({"scenario": "../../etc/passwd"}, 404),
    ({"strategy": "magic"}, 422),
    ({"seed": -1}, 422),
    ({"seed": 2 ** 63}, 422),
])
def test_bad_requests_are_rejected_with_a_reason(api, bad, code):
    r = api.post("/api/runs", json={**REQ, **bad})
    assert r.status_code == code, r.text
    assert r.json()["detail"]


def test_scenario_must_be_a_listed_name_not_a_path(api, tmp_path):
    other = tmp_path / "elsewhere" / "sneaky.yaml"
    other.parent.mkdir()
    other.write_text('name: sneaky\n', encoding="utf-8")
    assert api.post("/api/runs", json={**REQ, "scenario": str(other)}).status_code == 404


def test_unknown_run_is_404(api):
    assert api.get("/api/runs/999").status_code == 404
    assert api.get("/api/runs/999/playback").status_code == 404


def test_missing_road_network_is_503(api, monkeypatch):
    from app import runner

    monkeypatch.setattr(runner, "graph_available", lambda: False)
    r = api.post("/api/runs", json=REQ)
    assert r.status_code == 503 and "engine.graph --download" in r.json()["detail"]


def test_no_database_is_503_not_500(api, monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    r = api.get("/api/runs/1")
    assert r.status_code == 503 and "DATABASE_URL" in r.json()["detail"]


def test_unreachable_database_is_503(api, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none")
    assert api.get("/api/runs/1").status_code == 503


def test_a_crashing_run_is_reported_failed(api, monkeypatch):
    from app import runner

    def boom(*a, **k):
        raise RuntimeError("dispatcher exploded")

    monkeypatch.setattr(runner, "run_scenario", boom)
    run_id = start(api)
    body = wait_for(api, run_id)
    assert body["status"] == "failed" and "dispatcher exploded" in body["error"] and body["summary"] is None
    r = api.get(f"/api/runs/{run_id}/playback")
    assert r.status_code == 409 and "failed" in r.json()["detail"]


def test_playback_before_the_run_finishes_is_409(api, monkeypatch):
    from app import runner

    monkeypatch.setattr(runner, "submit", lambda run_id: None)
    r = api.get(f"/api/runs/{start(api)}/playback")
    assert r.status_code == 409 and "queued" in r.json()["detail"]


# ---------------------------------------------------------------- playback
def test_playback_matches_what_the_simulator_did(api, grid):
    run_id = start(api)
    wait_for(api, run_id)
    r = api.get(f"/api/runs/{run_id}/playback")
    assert r.status_code == 200
    p = r.json()
    direct = run_scenario(grid, load_scenario("mini"), "greedy", 7)
    Playback.model_validate(p)                                # the documented OpenAPI shape is the real one

    assert "SIMULATED" in p["data_notice"] and "SAMPLE" in p["data_notice"]
    assert p["window"] == {"start": 17 * 3600, "end": direct.summary["sim_window"]["last_event"]}
    assert [s["id"] for s in p["stores"]] == [0, 1, 2]
    assert all("(SAMPLE)" in s["name"] and 77.58 < s["lon"] < 77.69 for s in p["stores"])

    # trips: [lon, lat, t] per rider, edge-level, time never goes backwards
    assert [t["rider_id"] for t in p["trips"]] == list(range(6))
    for trip in p["trips"]:
        want = direct.trajectories[trip["rider_id"]]
        assert len(trip["path"]) == len(want)                 # compressed, NOT downsampled
        for got, exp in zip(trip["path"], want):
            assert got[0] == pytest.approx(exp[0], abs=6e-6)  # 5 decimals ~ 1 m
            assert got[1] == pytest.approx(exp[1], abs=6e-6)
            assert got[2] == pytest.approx(exp[2], abs=0.051)
        times = [pt[2] for pt in trip["path"]]
        assert times == sorted(times)

    assert p["events"] == json.loads(json.dumps(direct.events))
    assert p["metrics"] == json.loads(json.dumps(direct.snapshots))

    assert [o["id"] for o in p["orders"]] == [o.id for o in direct.orders]
    for got, o in zip(p["orders"], direct.orders):
        assert got["lon"] == pytest.approx(float(grid.lon[o.customer_node]), abs=6e-6)
        assert got["lat"] == pytest.approx(float(grid.lat[o.customer_node]), abs=6e-6)
        assert (got["status"], got["rider_id"], got["store_id"]) == (o.status, o.rider_id, o.store_id)
        assert got["delivered_at"] == pytest.approx(o.delivered_at)
        assert got["deadline"] == pytest.approx(o.deadline)


def test_playback_is_gzipped(api):
    run_id = start(api)
    wait_for(api, run_id)
    r = api.get(f"/api/runs/{run_id}/playback", headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip"
    assert int(r.headers["content-length"]) < len(r.content) / 3      # r.content is the decoded body


# ---------------------------------------------------------------- compare
def test_compare_runs_every_strategy_on_identical_orders(api):
    r = api.post("/api/compare", json={"scenario": "mini", "seed": 3, "strategies": ["insertion", "greedy"]})
    assert r.status_code == 202, r.text
    ids = r.json()["run_ids"]
    runs = [wait_for(api, i) for i in ids]
    assert [x["strategy"] for x in runs] == ["insertion", "greedy"]      # same order as requested
    assert all(x["status"] == "done" and x["seed"] == 3 for x in runs)
    inputs = []
    for i in ids:
        orders = api.get(f"/api/runs/{i}/playback").json()["orders"]
        inputs.append([(o["id"], o["created_at"], o["lon"], o["lat"], o["deadline"]) for o in orders])
    assert inputs[0] == inputs[1]


@pytest.mark.parametrize("strategies", [[], ["greedy"], ["greedy", "greedy"], ["greedy", "magic"]])
def test_compare_needs_two_distinct_known_strategies(api, strategies):
    r = api.post("/api/compare", json={"scenario": "mini", "seed": 1, "strategies": strategies})
    assert r.status_code == 422
    assert api.get("/api/runs/1").status_code == 404      # nothing was created

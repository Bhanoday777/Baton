"""GET /api/network/roads: road shapes + SIMULATED congestion multipliers for the map."""
from fastapi.testclient import TestClient

from app import runner
from app.main import app
from engine.graph import RoadGraph, traffic_multiplier

client = TestClient(app)


def toy() -> RoadGraph:
    lon, lat = [77.60, 77.61, 77.62], [12.93, 12.93, 12.93]
    return RoadGraph.from_edges(lon, lat, [
        (0, 1, None, "primary", None), (1, 0, None, "primary", None),   # two-way: draw once
        (1, 2, None, "other", None),                                    # one-way
    ])


def use_toy(monkeypatch):
    g = toy()
    monkeypatch.setattr(runner, "get_graph", lambda: g)
    monkeypatch.setattr(runner, "graph_available", lambda: True)


def test_roads_are_real_geometry_drawn_once_per_two_way_street(monkeypatch):
    use_toy(monkeypatch)
    body = client.get("/api/network/roads").json()
    assert body["roads"] == [
        {"major": True, "path": [[77.6, 12.93], [77.61, 12.93]]},
        {"major": False, "path": [[77.61, 12.93], [77.62, 12.93]]},
    ]


def test_multipliers_come_from_the_engine_for_all_24_hours(monkeypatch):
    use_toy(monkeypatch)
    body = client.get("/api/network/roads").json()
    assert body["major_multiplier"] == [traffic_multiplier(h, True) for h in range(24)]
    assert body["other_multiplier"] == [traffic_multiplier(h, False) for h in range(24)]
    assert "SIMULATED" in body["notice"]


def test_roads_without_a_cached_network_is_503(monkeypatch):
    monkeypatch.setattr(runner, "graph_available", lambda: False)
    r = client.get("/api/network/roads")
    assert r.status_code == 503 and "download" in r.json()["detail"]

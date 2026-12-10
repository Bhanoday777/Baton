from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_reports_db_honestly(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["db"]["status"] == "unconfigured"


def test_health_db_down(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none")
    body = client.get("/api/health").json()
    assert body["db"]["status"] == "down"


def test_network_info_shape(monkeypatch, tmp_path):
    monkeypatch.setenv("BATON_DATA_DIR", str(tmp_path))  # empty dir -> not cached
    body = client.get("/api/network/info").json()
    assert body["cached"] is False and body["hint"]
    assert body["bbox"] == {"north": 12.99, "south": 12.9, "east": 77.68, "west": 77.59}


def test_network_info_cached(monkeypatch, tmp_path):
    (tmp_path / "bengaluru_drive.graphml").write_text("<x/>")
    (tmp_path / "bengaluru_drive.meta.json").write_text('{"nodes": 10, "edges": 20, "dropped_nodes": 1}')
    monkeypatch.setenv("BATON_DATA_DIR", str(tmp_path))
    body = client.get("/api/network/info").json()
    assert body["cached"] is True and body["nodes"] == 10 and body["edges"] == 20

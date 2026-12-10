"""GET /api/benchmarks serves whatever bench.py last wrote. No database needed."""
import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_serves_the_bench_file_unchanged(monkeypatch, tmp_path):
    data = {"machine": {"cpu": "x"}, "workers": 2, "seeds": [1], "runs": [{"scenario": "normal"}],
            "serial_insertion": []}
    f = tmp_path / "benchmarks.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BATON_BENCHMARKS_PATH", str(f))
    body = client.get("/api/benchmarks").json()
    assert {k: body[k] for k in data} == data
    assert body["generated_at"]                      # file time, so the UI can say how old the numbers are


def test_no_results_yet_is_404_with_the_command(monkeypatch, tmp_path):
    monkeypatch.setenv("BATON_BENCHMARKS_PATH", str(tmp_path / "missing.json"))
    r = client.get("/api/benchmarks")
    assert r.status_code == 404 and "bench.py" in r.json()["detail"]


def test_default_path_finds_the_repo_results(monkeypatch):
    monkeypatch.delenv("BATON_BENCHMARKS_PATH", raising=False)
    r = client.get("/api/benchmarks")
    assert r.status_code == 200 and r.json()["runs"]

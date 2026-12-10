import json

from fastapi import APIRouter, HTTPException, Response

from app import runner
from app.db import repository
from app.schemas.runs import (CompareCreated, CompareRequest, Playback, RunCreated, RunRequest, RunStatus)
from engine.scenarios import list_scenarios, load_scenario

router = APIRouter()


def _start(scenario_name: str, strategies: list[str], seed: int) -> list[int]:
    # only names from the scenario folder: load_scenario would also accept a file path
    if scenario_name not in list_scenarios():
        raise HTTPException(404, f"unknown scenario {scenario_name!r}; available: {list_scenarios()}")
    if not runner.graph_available():
        raise HTTPException(503, "road network not cached; run `python -m engine.graph --download` once")
    run_ids = repository.create_runs(load_scenario(scenario_name), strategies, seed)
    for run_id in run_ids:
        runner.submit(run_id)
    return run_ids


def _run_or_404(run_id: int) -> dict:
    run = repository.get_run(run_id)
    if run is None:
        raise HTTPException(404, f"run {run_id} not found")
    return run


@router.post("/runs", status_code=202, response_model=RunCreated)
def create_run(req: RunRequest) -> RunCreated:
    """Queue a simulation. Poll GET /runs/{id} until status is `done` or `failed`."""
    return RunCreated(run_id=_start(req.scenario, [req.strategy], req.seed)[0])


@router.post("/compare", status_code=202, response_model=CompareCreated)
def compare(req: CompareRequest) -> CompareCreated:
    """Queue one run per strategy on identical inputs (same scenario + seed = same orders)."""
    return CompareCreated(run_ids=_start(req.scenario, req.strategies, req.seed))


@router.get("/runs/{run_id}", response_model=RunStatus)
def get_run(run_id: int) -> RunStatus:
    return RunStatus(**_run_or_404(run_id))


@router.get("/runs/{run_id}/playback", response_model=Playback)
def playback(run_id: int) -> Response:
    """Trips, orders, events, per-minute metrics and stores of a finished run (gzip-compressed)."""
    run = _run_or_404(run_id)
    if run["status"] != "done":
        why = f": {run['error']}" if run["error"] else ""
        raise HTTPException(409, f"run {run_id} is {run['status']}{why}; playback exists only for finished runs")
    # Serialised directly: validating ~50k waypoints through pydantic on every request buys nothing
    # (tests validate the payload against the Playback model instead).
    body = json.dumps(repository.load_playback(run_id), separators=(",", ":"))
    return Response(body, media_type="application/json")

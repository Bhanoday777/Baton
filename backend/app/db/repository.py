"""All reads and writes of runs. The API and the background runner never build SQL themselves.

Playback size (see docs/decisions.md D23): coordinates are rounded to 5 decimals (~1 m) and times
to 0.1 s, then gzip does the rest. No waypoint is dropped, so riders follow the real road shape.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from engine.scenarios import Scenario
from engine.simulator import SimResult

from .models import EventRow, MetricSnapshot, OrderRow, ScenarioRow, SimulationRun, Store
from .session import session_scope

COORD_DECIMALS = 5
TIME_DECIMALS = 1
DATA_NOTICE = "Traffic is SIMULATED. Stores and orders are SAMPLE data."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _point(lon: float, lat: float) -> str:
    return f"SRID=4326;POINT({float(lon)!r} {float(lat)!r})"


def _opt(x) -> float | None:
    return None if x is None else float(x)


# ----------------------------------------------------------------------------- runs
def create_runs(scenario: Scenario, strategies: list[str], seed: int) -> list[int]:
    """Insert one queued run per strategy, all in one transaction."""
    config = scenario.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    with session_scope() as s:
        s.execute(pg_insert(ScenarioRow).values(name=scenario.name, config_hash=digest, config=config)
                  .on_conflict_do_nothing())
        scenario_id = s.scalar(select(ScenarioRow.id).where(ScenarioRow.name == scenario.name,
                                                            ScenarioRow.config_hash == digest))
        runs = [SimulationRun(scenario_id=scenario_id, strategy=st, seed=seed, status="queued", created_at=_now())
                for st in strategies]
        for run in runs:           # flush one by one so ids follow the requested order
            s.add(run)
            s.flush()
        return [run.id for run in runs]


def get_run(run_id: int) -> dict | None:
    with session_scope() as s:
        row = s.execute(select(SimulationRun, ScenarioRow.name)
                        .join(ScenarioRow, ScenarioRow.id == SimulationRun.scenario_id)
                        .where(SimulationRun.id == run_id)).first()
        if row is None:
            return None
        run, name = row
        return {"id": run.id, "scenario": name, "strategy": run.strategy, "seed": run.seed, "status": run.status,
                "error": run.error, "created_at": run.created_at, "started_at": run.started_at,
                "finished_at": run.finished_at, "wall_seconds": run.wall_seconds, "summary": run.summary,
                "latency": run.latency, "dispatcher": run.dispatcher_stats}


def start_run(run_id: int) -> tuple[Scenario, str, int]:
    """Mark a run as running and return exactly what it was created with."""
    with session_scope() as s:
        run = s.get(SimulationRun, run_id)
        run.status, run.started_at = "running", _now()
        config = s.get(ScenarioRow, run.scenario_id).config
        return Scenario.model_validate(config), run.strategy, run.seed


def fail_run(run_id: int, error: str) -> None:
    with session_scope() as s:
        s.execute(update(SimulationRun).where(SimulationRun.id == run_id)
                  .values(status="failed", error=error, finished_at=_now()))


def fail_interrupted_runs() -> int:
    """At startup: anything still queued/running belonged to a process that is gone."""
    with session_scope() as s:
        res = s.execute(update(SimulationRun).where(SimulationRun.status.in_(("queued", "running")))
                        .values(status="failed", error="interrupted by a server restart", finished_at=_now()))
        return res.rowcount


# ----------------------------------------------------------------------------- saving a result
def _encode_trips(res: SimResult) -> bytes:
    trips = [{"rider_id": r.id, "home_store_id": r.home_store_id,
              "path": [[round(lon, COORD_DECIMALS), round(lat, COORD_DECIMALS), round(t, TIME_DECIMALS)]
                       for lon, lat, t in res.trajectories[r.id]]}
             for r in res.riders]
    return gzip.compress(json.dumps(trips, separators=(",", ":")).encode(), compresslevel=6)


def _store_id(s, graph, store) -> int:
    lon, lat = float(graph.lon[store.node]), float(graph.lat[store.node])
    s.execute(pg_insert(Store).values(key=store.key, name=store.name, lon=lon, lat=lat, geom=_point(lon, lat))
              .on_conflict_do_nothing())
    return s.scalar(select(Store.id).where(Store.key == store.key, Store.lon == lon, Store.lat == lat))


def save_result(run_id: int, graph, res: SimResult) -> None:
    """Persist a finished simulation. One transaction: a run is `done` only if all of it was written."""
    with session_scope() as s:
        store_ids = [_store_id(s, graph, st) for st in res.stores]       # res.stores[i].id == i
        if res.orders:
            s.execute(insert(OrderRow), [{
                "run_id": run_id, "order_no": o.id, "store_id": store_ids[o.store_id], "zone": o.zone,
                "customer_geom": _point(graph.lon[o.customer_node], graph.lat[o.customer_node]),
                "created_at": float(o.created_at), "deadline": float(o.deadline), "prep_s": float(o.prep_s),
                "assigned_at": _opt(o.assigned_at), "picked_up_at": _opt(o.picked_up_at),
                "delivered_at": _opt(o.delivered_at), "rider_id": o.rider_id, "status": o.status,
                "at_risk": bool(o.at_risk), "fail_reason": o.fail_reason} for o in res.orders])
        if res.events:
            s.execute(insert(EventRow), [{
                "run_id": run_id, "seq": i, "t": float(e["t"]), "type": e["type"],
                "payload": {k: v for k, v in e.items() if k not in ("t", "type")}} for i, e in enumerate(res.events)])
        s.execute(insert(MetricSnapshot), [{"run_id": run_id, "seq": i, "t": float(m["t"]), "metrics": m}
                                           for i, m in enumerate(res.snapshots)])
        s.execute(update(SimulationRun).where(SimulationRun.id == run_id).values(
            status="done", finished_at=_now(), wall_seconds=res.wall_seconds, summary=res.summary,
            latency=res.latency, dispatcher_stats=res.dispatcher_stats, store_ids=store_ids,
            trajectories_gz=_encode_trips(res)))


# ----------------------------------------------------------------------------- playback
def load_playback(run_id: int) -> dict:
    """Everything the frontend needs to replay a finished run. Call only for `done` runs."""
    run = get_run(run_id)
    with session_scope() as s:
        store_ids, blob = s.execute(select(SimulationRun.store_ids, SimulationRun.trajectories_gz)
                                    .where(SimulationRun.id == run_id)).one()
        rows = {st.id: st for st in s.scalars(select(Store).where(Store.id.in_(store_ids)))}
        engine_id = {db_id: i for i, db_id in enumerate(store_ids)}
        stores = [{"id": i, "key": rows[d].key, "name": rows[d].name,
                   "lon": round(rows[d].lon, COORD_DECIMALS), "lat": round(rows[d].lat, COORD_DECIMALS)}
                  for i, d in enumerate(store_ids)]

        cols = OrderRow.__table__.c
        orders = [{
            "id": o.order_no, "store_id": engine_id[o.store_id], "zone": o.zone,
            "lon": round(o.lon, COORD_DECIMALS), "lat": round(o.lat, COORD_DECIMALS),
            "created_at": o.created_at, "deadline": o.deadline, "prep_s": o.prep_s, "assigned_at": o.assigned_at,
            "picked_up_at": o.picked_up_at, "delivered_at": o.delivered_at, "rider_id": o.rider_id,
            "status": o.status, "at_risk": o.at_risk, "fail_reason": o.fail_reason,
        } for o in s.execute(select(
            *[c for c in cols if c.name != "customer_geom"],
            func.ST_X(cols.customer_geom).label("lon"), func.ST_Y(cols.customer_geom).label("lat"),
        ).where(cols.run_id == run_id).order_by(cols.order_no))]

        events = [{"t": t, "type": typ, **payload} for t, typ, payload in s.execute(
            select(EventRow.t, EventRow.type, EventRow.payload)
            .where(EventRow.run_id == run_id).order_by(EventRow.seq))]
        metrics = list(s.scalars(select(MetricSnapshot.metrics)
                                 .where(MetricSnapshot.run_id == run_id).order_by(MetricSnapshot.seq)))
    window = run["summary"]["sim_window"]
    return {
        "run_id": run_id, "scenario": run["scenario"], "strategy": run["strategy"], "seed": run["seed"],
        "data_notice": DATA_NOTICE,
        "window": {"start": window["start"], "end": window["last_event"]},
        "stores": stores, "trips": json.loads(gzip.decompress(blob)), "orders": orders,
        "events": events, "metrics": metrics,
    }


# ----------------------------------------------------------------------------- read-only queries for the ops copilot
# These touch only `events` and `metric_snapshots`, always filtered to one run, always parameterised.
def metric_rows(run_id: int, t0: float, t1: float) -> list[tuple[int, float, dict]]:
    with session_scope() as s:
        return [tuple(r) for r in s.execute(
            select(MetricSnapshot.seq, MetricSnapshot.t, MetricSnapshot.metrics)
            .where(MetricSnapshot.run_id == run_id, MetricSnapshot.t >= t0, MetricSnapshot.t <= t1)
            .order_by(MetricSnapshot.seq))]


def event_rows(run_id: int, t0: float, t1: float, types: list[str], limit: int) -> list[tuple[int, float, str, dict]]:
    with session_scope() as s:
        return [tuple(r) for r in s.execute(
            select(EventRow.seq, EventRow.t, EventRow.type, EventRow.payload)
            .where(EventRow.run_id == run_id, EventRow.t >= t0, EventRow.t <= t1, EventRow.type.in_(types))
            .order_by(EventRow.seq).limit(limit))]


def event_counts(run_id: int, t0: float, t1: float) -> list[tuple[str, int]]:
    with session_scope() as s:
        return [tuple(r) for r in s.execute(
            select(EventRow.type, func.count())
            .where(EventRow.run_id == run_id, EventRow.t >= t0, EventRow.t <= t1)
            .group_by(EventRow.type).order_by(EventRow.type))]

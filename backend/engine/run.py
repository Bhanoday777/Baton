"""Run one scenario with one strategy and print the summary.

    python -m engine.run --scenario normal --strategy greedy --seed 42
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from . import graph as graph_mod
from .demand import generate_orders
from .dispatch import available, get_dispatcher
from .model import Order
from .scenarios import Scenario, ScenarioError, load_scenario, resolve_stores
from .simulator import SimResult, Simulator


def run_scenario(graph, scenario: Scenario, strategy: str, seed: int,
                 orders: list[Order] | None = None) -> SimResult:
    """Generate (or reuse) the day's orders and simulate them under one strategy.

    Pass the same `orders` to several strategies to compare them on identical inputs.
    """
    if orders is None:
        orders = generate_orders(graph, scenario, resolve_stores(scenario, graph), seed)
    return Simulator(graph, scenario, orders, get_dispatcher(strategy), seed).run()


def _hhmm(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}"


def format_report(res: SimResult) -> str:
    s, o = res.summary, res.summary["orders"]
    d = s["delivery_minutes"]
    lat = res.latency["on_order"]
    lines = [
        f"scenario={s['scenario']}  strategy={s['strategy']}  seed={s['seed']}   (all demand/traffic SIMULATED, stores SAMPLE)",
        f"orders            {o['total']}  delivered {o['delivered']}  failed {o['failed']} {o['failed_reasons'] or ''}",
        f"on-time           {s['on_time_pct']}%   ({o['on_time']} on time, {o['late']} late, {o['failed']} failed)",
        f"delivery minutes  avg {d['avg']}  p50 {d['p50']}  p90 {d['p90']}",
        f"at-risk flagged   {o['at_risk_flagged']}   infeasible even in best case {o['infeasible_best_case']}",
        f"total km          {s['total_km']}",
        f"rider utilization {s['rider_utilization']:.1%}   orders/rider-hour {s['orders_per_rider_hour']}",
        f"queue length      max {s['queue']['max']}  avg {s['queue']['avg']}",
        f"last event        {_hhmm(s['sim_window']['last_event'])} sim time",
        "-- wall-clock (not part of the deterministic summary) --",
        f"decision latency  on_order p50 {lat['p50_ms']} ms  p95 {lat['p95_ms']} ms  max {lat['max_ms']} ms  (n={lat['count']})",
        f"simulation wall   {res.wall_seconds:.2f} s   route cache {res.router_cache}",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.run", description=__doc__)
    ap.add_argument("--scenario", default="normal", help="scenario name (backend/scenarios/*.yaml) or a path")
    ap.add_argument("--strategy", default="greedy", help=f"one of {available()}")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--json", action="store_true", help="print the deterministic summary as JSON only")
    ap.add_argument("--save", metavar="PATH", help="write summary + events + trajectories as JSON")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        scenario = load_scenario(a.scenario)
        get_dispatcher(a.strategy)
        t0 = time.perf_counter()
        graph = graph_mod.load_graph()
        load_s = time.perf_counter() - t0
        res = run_scenario(graph, scenario, a.strategy, a.seed)
    except (ScenarioError, KeyError, NotImplementedError, FileNotFoundError) as e:
        print(f"error: {e.args[0] if e.args else e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res.summary, indent=2, sort_keys=True))
    else:
        print(f"graph loaded in {load_s:.2f}s")
        print(format_report(res))
    if a.save:
        with open(a.save, "w", encoding="utf-8") as f:
            json.dump({"summary": res.summary, "events": res.events, "snapshots": res.snapshots,
                       "trajectories": res.trajectories}, f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

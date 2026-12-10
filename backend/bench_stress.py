"""Stress test of the latency target: insertion p95 < 50 ms with 20 riders and 100 open orders.

    python bench_stress.py                 # 300 timed decisions on the real network

The normal benchmark rarely gets that busy, so this builds the situation directly: 20 riders, each
already holding 5 orders (2 in the bag, 3 still to pick up: an 8-stop plan), at 19:30 SIMULATED
dinner traffic. Then it times one insertion decision per new "probe" order. Probes are not applied,
so every decision faces exactly the same 100 open orders. As in the simulator, `prepare()` (store
trees for the hour) runs beforehand and is not part of decision latency. Orders are SAMPLE data.
"""
from __future__ import annotations

import argparse
import dataclasses
import time

import numpy as np

from engine.demand import generate_orders
from engine.dispatch.insertion import InsertionDispatcher
from engine.model import Rider, SimState, Stop
from engine.routing import Router
from engine.scenarios import load_scenario, resolve_stores

TARGET_P95_MS = 50.0
N_RIDERS = 20
ORDERS_PER_RIDER = 5
IN_BAG = 2
NOW = 19.5 * 3600


def build_state(graph, n_probes: int = 300, seed: int = 1):
    """(state with 100 open orders on 20 riders, `n_probes` brand-new orders to time)."""
    scenario = load_scenario("dinner_rush")
    stores = resolve_stores(scenario, graph)
    rng = np.random.default_rng(seed)
    n_open = N_RIDERS * ORDERS_PER_RIDER

    pool = []
    day = 0
    while len(pool) < n_open + n_probes:           # one day is ~900 orders; take more days if needed
        pool += generate_orders(graph, scenario, stores, seed + day)
        day += 1
    pool = [pool[i] for i in rng.permutation(len(pool))]
    pool = [dataclasses.replace(o, id=i, prep_s=o.prep_s) for i, o in enumerate(pool[: n_open + n_probes])]

    router = Router(graph, scale=scenario.traffic.speed_scale)
    per_store = scenario.riders_per_store()
    homes = [s for s in stores for _ in range(per_store[s.key])]
    held, probes = pool[:n_open], pool[n_open:]

    riders, orders = [], {}
    for rid, home in enumerate(homes):
        mine = held[rid * ORDERS_PER_RIDER: (rid + 1) * ORDERS_PER_RIDER]
        for k, o in enumerate(mine):
            o.store_id = home.id
            o.created_at = NOW - float(rng.uniform(0, 300))
            o.deadline = o.created_at + 600
            o.status, o.rider_id = ("picked_up" if k < IN_BAG else "assigned"), rid
            orders[o.id] = o
        bag, waiting = mine[:IN_BAG], mine[IN_BAG:]
        plan = ([Stop("drop", o.id, o.customer_node) for o in bag]
                + [Stop("pickup", o.id, home.node) for o in waiting]
                + [Stop("drop", o.id, o.customer_node) for o in waiting])
        # riders are out on the road: start them at one of their customers
        riders.append(Rider(rid, home.id, home.node, scenario.fleet.capacity, mine[0].customer_node,
                            state="delivering", plan=plan, bag=[o.id for o in bag]))

    for o in probes:
        o.created_at, o.deadline, o.status, o.rider_id = NOW, NOW + 600, "created", None
        orders[o.id] = o
    return SimState(graph, router, scenario, stores, riders, orders, t=NOW), probes


def measure(graph, n_probes: int = 300, seed: int = 1) -> dict:
    state, probes = build_state(graph, n_probes, seed)
    dispatcher = InsertionDispatcher()
    dispatcher.prepare(state)
    ms = []
    for order in probes:
        t0 = time.perf_counter()
        dispatcher.on_order(order, state)
        ms.append((time.perf_counter() - t0) * 1000.0)
    stats = dispatcher.stats()
    return {
        "decisions": len(ms),
        "decisions_with_100_plus_open": stats["latency_by_open_orders"][">=100"]["count"],
        "p50_ms": round(float(np.percentile(ms, 50)), 2),
        "p95_ms": round(float(np.percentile(ms, 95)), 2),
        "max_ms": round(max(ms), 2),
        "mean_candidates": stats["mean_candidates_per_decision"],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--decisions", type=int, default=300)
    ap.add_argument("--seeds", nargs="*", type=int, default=[1, 2, 3])
    a = ap.parse_args(argv)
    from engine import graph as graph_mod
    graph = graph_mod.load_graph()
    worst = 0.0
    for seed in a.seeds:
        r = measure(graph, a.decisions, seed)
        worst = max(worst, r["p95_ms"])
        print(f"seed {seed}: {r['decisions_with_100_plus_open']}/{r['decisions']} decisions with >=100 open orders  "
              f"p50 {r['p50_ms']} ms  p95 {r['p95_ms']} ms  max {r['max_ms']} ms  "
              f"({r['mean_candidates']} candidate insertions each)")
    met = worst < TARGET_P95_MS
    print(f"worst p95 {worst} ms vs target {TARGET_P95_MS:.0f} ms -> {'MET' if met else 'NOT MET'}")
    return 0 if met else 1


if __name__ == "__main__":
    raise SystemExit(main())

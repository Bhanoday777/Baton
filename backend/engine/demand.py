"""Seeded order generator: a Poisson process whose rate depends on zone x time of day.

Orders are generated *before* the simulation and do not depend on the dispatch
strategy, so every strategy sees identical inputs for the same (scenario, seed).
All demand is SIMULATED (sample zones and rates, not real order data).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .graph import RoadGraph
from .model import PROMISE_S, SERVICE_S, Order, Store
from .routing import shortest_path_tree
from .scenarios import Scenario

SLICE_S = 900   # rate is piecewise-constant over 15-minute slices


@dataclass(frozen=True)
class Zone:
    name: str
    lat: float
    lon: float
    radius_m: float
    base_rate: float    # orders/hour at hourly-profile multiplier 1.0


# SAMPLE zones. Koramangala is the busiest. Customers are drawn from road nodes within radius_m.
# Radii are ~1 km because a 10-minute promise at two-wheeler city speeds cannot reach much further
# (see docs/decisions.md D10). BTM is the edge zone: it is served from Koramangala's store.
ZONES = (
    Zone("koramangala", 12.9352, 77.6245, 1000, 28.0),
    Zone("indiranagar", 12.9719, 77.6412, 900, 18.0),
    Zone("hsr", 12.9116, 77.6474, 1000, 18.0),
    Zone("btm", 12.9190, 77.6160, 700, 8.0),
)

# Multiplier on base_rate by hour of day; dinner peak 19:00-21:00, smaller lunch bump.
HOURLY_PROFILE = {
    8: 0.45, 9: 0.45, 10: 0.55, 11: 0.55, 12: 0.8, 13: 0.8, 14: 0.5, 15: 0.5, 16: 0.5,
    17: 0.8, 18: 0.8, 19: 1.15, 20: 1.15, 21: 0.6, 22: 0.6,
}


def zone_nodes(graph: RoadGraph, zone: Zone) -> np.ndarray:
    """Road nodes within the zone radius (falls back to the nearest node for tiny graphs)."""
    k = np.cos(np.radians(zone.lat))
    dy = (graph.lat - zone.lat) * 111_320.0
    dx = (graph.lon - zone.lon) * 111_320.0 * k
    d2 = dx * dx + dy * dy
    nodes = np.nonzero(d2 <= zone.radius_m ** 2)[0]
    return nodes if len(nodes) else np.array([int(np.argmin(d2))])


def rate_per_hour(zone: Zone, scenario: Scenario, t: float) -> float:
    return zone.base_rate * HOURLY_PROFILE.get(int(t // 3600) % 24, 0.5) * scenario.demand_factor(t)


def generate_orders(graph: RoadGraph, scenario: Scenario, stores: list[Store], seed: int) -> list[Order]:
    """All orders of the day, sorted by creation time, ids 0..N-1.

    Per (15-min slice, zone): count ~ Poisson(rate x slice length), creation
    times uniform in the slice, customer node uniform over the zone's nodes.
    Store = lowest free-flow travel time store -> customer (3 Dijkstra trees).
    """
    rng = np.random.default_rng(seed)
    nodes_of = [zone_nodes(graph, z) for z in ZONES]
    raw: list[tuple[float, int, int]] = []      # (t, zone index, customer node)
    t0 = float(scenario.start_s)
    while t0 < scenario.end_s:
        t1 = min(t0 + SLICE_S, float(scenario.end_s))
        mid = (t0 + t1) / 2
        for zi, z in enumerate(ZONES):
            lam = rate_per_hour(z, scenario, mid) * (t1 - t0) / 3600.0
            n = int(rng.poisson(lam))
            if n:
                ts = rng.uniform(t0, t1, n)
                picks = rng.integers(0, len(nodes_of[zi]), n)
                raw.extend((round(float(t), 1), zi, int(nodes_of[zi][p])) for t, p in zip(ts, picks))
        t0 = t1
    raw.sort(key=lambda r: (r[0], r[1], r[2]))
    prep = np.round(rng.uniform(90.0, 150.0, len(raw)), 1)

    free_flow = graph.weights(None)
    trees = [shortest_path_tree(graph, s.node, free_flow) for s in stores]
    orders = []
    for i, (t, zi, node) in enumerate(raw):
        costs = [tr.cost(node) for tr in trees]
        sid = int(np.argmin(costs))             # ties -> lowest store id
        orders.append(Order(i, t, t + PROMISE_S, sid, node, ZONES[zi].name, float(prep[i]), SERVICE_S,
                            original_store_id=sid))
    return orders

import json

from engine.demand import generate_orders
import pytest

from engine.dispatch import GreedyDispatcher, get_dispatcher
from engine.scenarios import load_scenario, resolve_stores
from engine.simulator import Simulator
from tests.helpers import make_scenario, random_grid


def summary(g, sc, seed, orders=None, strategy="greedy"):
    orders = orders or generate_orders(g, sc, resolve_stores(sc, g), seed)
    r = Simulator(g, sc, orders, get_dispatcher(strategy), seed).run()
    return json.dumps(r.summary, sort_keys=True), r


def test_same_scenario_seed_strategy_is_byte_identical():
    g = random_grid(seed=3)
    sc = make_scenario(disruptions=[{"type": "rider_dropout", "start": "17:40", "count": 2},
                                    {"type": "store_outage", "store": "hsr", "start": "18:00", "end": "18:40"}])
    a, ra = summary(g, sc, 11)
    b, rb = summary(g, sc, 11)
    assert a == b
    assert ra.events == rb.events and ra.trajectories == rb.trajectories and ra.snapshots == rb.snapshots


def test_different_seed_differs():
    g = random_grid(seed=3)
    sc = make_scenario()
    assert summary(g, sc, 1)[0] != summary(g, sc, 2)[0]


def test_replaying_same_orders_does_not_leak_state():
    g = random_grid(seed=3)
    sc = make_scenario()
    orders = generate_orders(g, sc, resolve_stores(sc, g), 4)
    a, _ = summary(g, sc, 4, orders)
    b, _ = summary(g, sc, 4, orders)         # the same Order objects are reused: runs must copy them
    assert a == b and all(o.status == "created" for o in orders)


def test_real_network_normal_day_deterministic_and_valid(real_graph):
    from tests.invariants import check_all
    sc = load_scenario("normal")
    a, ra = summary(real_graph, sc, 42)
    b, _ = summary(real_graph, sc, 42)
    assert a == b
    check_all(ra, real_graph)


@pytest.mark.parametrize("strategy", ["greedy", "insertion", "ortools"])
def test_every_strategy_is_deterministic(strategy):
    g = random_grid(seed=3)
    # OR-Tools is only guaranteed deterministic while no solve is cut off by its wall-clock limit, so it gets a
    # calm scenario (6 riders, normal demand, no dropout) and we assert that no solve was cut off. The others
    # get the harsher one, with a rider dropout.
    dis = [] if strategy == "ortools" else [{"type": "rider_dropout", "start": "17:40", "count": 2}]
    sc = make_scenario(end="18:30", disruptions=dis)
    a, ra = summary(g, sc, 5, strategy=strategy)
    b, rb = summary(g, sc, 5, strategy=strategy)
    assert a == b
    assert ra.events == rb.events and ra.trajectories == rb.trajectories
    if strategy == "ortools":
        assert ra.dispatcher_stats["solves"] > 0
        assert "time_limited" not in ra.dispatcher_stats["solve_status"]

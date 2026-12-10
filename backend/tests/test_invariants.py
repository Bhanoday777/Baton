"""Hypothesis invariants: many random seeds / fleets / disruptions on a synthetic grid city."""
from hypothesis import HealthCheck, given, settings, strategies as st

from engine.demand import generate_orders
from engine.dispatch import GreedyDispatcher, InsertionDispatcher
from engine.dispatch.ortools_pdp import OrToolsDispatcher
from engine.scenarios import resolve_stores
from engine.simulator import Simulator
from tests.chaos import ChaosDispatcher
from tests.helpers import make_scenario, random_grid
from tests.invariants import check_all

GRAPH = random_grid(rows=12, cols=12, seed=3)
KEYS = ["koramangala", "indiranagar", "hsr"]


@st.composite
def scenarios(draw):
    riders = draw(st.integers(2, 8))
    dis = []
    if draw(st.booleans()):
        dis.append({"type": "store_outage", "store": draw(st.sampled_from(KEYS)),
                    "start": "17:20", "end": draw(st.sampled_from(["17:50", "18:30"]))})
    if draw(st.booleans()):
        dis.append({"type": "rider_dropout", "start": "17:40", "count": draw(st.integers(1, riders - 1))})
    if draw(st.booleans()):
        dis.append({"type": "road_closure", "start": "17:30", "end": draw(st.sampled_from([None, "18:20"])),
                    "lat": draw(st.floats(12.91, 12.98)), "lon": draw(st.floats(77.60, 77.67)),
                    "radius_m": draw(st.integers(300, 1500)),
                    "classes": draw(st.sampled_from([["primary", "secondary"], ["primary", "secondary", "tertiary", "other"]]))})
    return make_scenario(
        fleet={"riders": riders, "capacity": draw(st.integers(1, 4))},
        demand={"multiplier": draw(st.floats(0.4, 2.5))},
        traffic={"speed_scale": draw(st.sampled_from([1.0, 1.4]))},
        disruptions=dis)


def run(sc, seed, dispatcher):
    orders = generate_orders(GRAPH, sc, resolve_stores(sc, GRAPH), seed)
    return Simulator(GRAPH, sc, orders, dispatcher, seed).run()


SET = settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@SET
@given(scenarios(), st.integers(0, 10_000))
def test_greedy_invariants(sc, seed):
    res = run(sc, seed, GreedyDispatcher())
    assert res.orders, "generator produced no orders"
    check_all(res, GRAPH)


@SET
@given(scenarios(), st.integers(0, 10_000), st.integers(0, 10_000))
def test_chaos_multistop_invariants(sc, seed, dseed):
    """Random insertion positions, random re-plans: bags of up to 4, truncated legs, requeues."""
    res = run(sc, seed, ChaosDispatcher(dseed))
    check_all(res, GRAPH)


@SET
@given(scenarios(), st.integers(0, 10_000))
def test_insertion_invariants(sc, seed):
    """Insertion batches orders into multi-stop plans: capacity, pickup-before-drop, dropouts, closures."""
    res = run(sc, seed, InsertionDispatcher())
    assert res.orders
    check_all(res, GRAPH)


@settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(scenarios(), st.integers(0, 10_000))
def test_ortools_invariants(sc, seed):
    """Full re-solves move orders between riders; the simulator must still honour every invariant.

    Short solve limit: the invariants must hold however far the search got, and this test is slow
    (each solve is real solver work), so it runs fewer examples than the cheap strategies.
    """
    res = run(sc, seed, OrToolsDispatcher(time_limit_s=0.2))
    assert res.orders
    check_all(res, GRAPH)
    assert res.dispatcher_stats["solves"] > 0

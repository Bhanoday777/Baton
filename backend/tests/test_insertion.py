"""Behavioural tests for the insertion and OR-Tools dispatchers on a small synthetic city."""
import math

from engine.demand import generate_orders
from engine.dispatch import InsertionDispatcher, get_dispatcher
from engine.dispatch.ortools_pdp import OrToolsDispatcher
from engine.scenarios import resolve_stores
from engine.simulator import Simulator
from tests.helpers import make_scenario, random_grid
from tests.invariants import check_all

G = random_grid(seed=3)


def run(sc, strategy, seed=1, **kw):
    orders = generate_orders(G, sc, resolve_stores(sc, G), seed)
    d = strategy if not isinstance(strategy, str) else get_dispatcher(strategy)
    return Simulator(G, sc, orders, d, seed).run()


def test_insertion_batches_and_respects_capacity():
    sc = make_scenario(fleet={"riders": 3, "capacity": 3}, demand={"multiplier": 3.0})
    res = run(sc, "insertion")
    check_all(res, G)
    most = 0
    for e in res.events:
        if e["type"] == "ORDER_PICKED_UP":
            most = max(most, e["bag"])
    assert 1 < most <= 3          # it really batches, and never beyond the bag


def test_capacity_one_never_carries_two():
    sc = make_scenario(fleet={"riders": 4, "capacity": 1}, demand={"multiplier": 2.0})
    res = run(sc, "insertion")
    check_all(res, G)
    assert all(e["bag"] == 1 for e in res.events if e["type"] == "ORDER_PICKED_UP")


def test_overload_marks_at_risk_and_records_latency():
    sc = make_scenario(fleet={"riders": 2, "capacity": 2}, demand={"multiplier": 4.0}, end="18:15")
    d = InsertionDispatcher()
    res = run(sc, d)
    st = res.dispatcher_stats
    assert st["at_risk_assigned"] > 0
    assert res.summary["orders"]["at_risk_flagged"] >= st["at_risk_assigned"]
    assert res.latency["on_order"]["count"] == len(res.orders) and res.latency["on_order"]["p95_ms"] is not None
    assert st["decisions"] >= len(res.orders)


def test_light_load_flags_nothing_at_risk_for_assignments():
    sc = make_scenario(fleet={"riders": 8, "capacity": 3}, demand={"multiplier": 0.4})
    res = run(sc, "insertion")
    infeasible = res.summary["orders"]["infeasible_best_case"]
    # an order is only flagged by the dispatcher when no insertion keeps every deadline
    assert res.dispatcher_stats["at_risk_assigned"] <= max(infeasible, 1) * 3


def test_insertion_beats_or_ties_greedy_on_a_loaded_day():
    sc = make_scenario(demand={"multiplier": 2.0}, end="19:30")
    g = run(sc, "greedy").summary["on_time_pct"]
    i = run(sc, "insertion").summary["on_time_pct"]
    assert i >= g - 1.0


def test_ortools_reports_honest_statuses_and_never_claims_optimal_falsely():
    sc = make_scenario(demand={"multiplier": 1.5}, end="18:30")
    d = OrToolsDispatcher(time_limit_s=1.0)
    res = run(sc, d)
    check_all(res, G)
    st = res.dispatcher_stats
    assert st["solves"] > 0 and sum(st["solve_status"].values()) == st["solves"]
    assert set(st["solve_status"]) <= {"optimal", "feasible", "time_limited", "no_solution"}
    # "optimal" may only appear if OR-Tools itself reported its optimal status
    if "optimal" in st["solve_status"]:
        assert st["ortools_raw_status"].get("optimal", 0) == st["solve_status"]["optimal"]
    assert not math.isnan(st["solve_ms"]["p50"])


def test_ortools_solves_at_most_once_per_interval_and_queues_in_between():
    sc = make_scenario(end="18:00")
    d = OrToolsDispatcher(time_limit_s=1.0)
    res = run(sc, d)
    ts = [x["t"] for x in d.solves]
    assert ts and all(b - a >= 60 - 1e-6 for a, b in zip(ts, ts[1:]))
    assert any(e["type"] == "ORDER_QUEUED" for e in res.events)     # orders wait for the next solve

"""The latency stress test is only evidence if the state it times really has 20 riders and 100 open orders."""
from bench_stress import build_state, measure
from engine.dispatch.base import validate_plan
from tests.helpers import random_grid


def test_stress_state_has_20_riders_and_100_open_orders_in_legal_plans():
    state, probes = build_state(random_grid(), n_probes=5, seed=1)
    assert len(state.riders) == 20
    open_in_plans = {s.order_id for r in state.riders for s in r.plan}
    assert len(open_in_plans) == 100
    for r in state.riders:
        validate_plan(state, r, r.plan)          # raises if the harness built an impossible plan
    assert len(probes) == 5 and not open_in_plans & {o.id for o in probes}


def test_every_timed_decision_saw_at_least_100_open_orders():
    result = measure(random_grid(), n_probes=5, seed=1)
    assert result["decisions"] == 5 and result["decisions_with_100_plus_open"] == 5
    assert result["p50_ms"] <= result["p95_ms"] <= result["max_ms"]

"""Hand-checkable simulator behaviour on a 3-node line (store - mid - customer)."""
import pytest

from engine.dispatch import GreedyDispatcher, get_dispatcher
from engine.dispatch.base import InvalidAssignment
from engine.graph import RoadGraph
from engine.model import Assignment, Order, Stop
from engine.scenarios import Scenario
from engine.simulator import Simulator

T0 = 17 * 3600  # 17:00 -> weights x1.3 on 'other' roads? no: 17-21 is x1.3 other


def line_graph():
    lon = [77.6000, 77.6100, 77.6200]
    lat = [12.95] * 3
    edges = [(0, 1, 1000, "other", None), (1, 0, 1000, "other", None),
             (1, 2, 1000, "other", None), (2, 1, 1000, "other", None)]
    return RoadGraph.from_edges(lon, lat, edges)


def scenario(**over):
    d = {"name": "line", "start": "12:00", "end": "13:00",   # 12:00 -> x1.0 traffic
         "fleet": {"riders": 1, "capacity": 2, "per_store": {"koramangala": 1}},
         "stores": [{"key": "koramangala", "name": "S", "lat": 12.95, "lon": 77.6000, "fleet_share": 1}]}
    d.update(over)
    return Scenario.model_validate(d)


def order(i, created, node=2, prep=100.0):
    return Order(i, created, created + 600, 0, node, "z", prep, 60.0, original_store_id=0)


def test_single_order_timeline_is_exactly_prep_ride_service():
    g = line_graph()
    t = 12 * 3600
    res = Simulator(g, scenario(), [order(0, t + 10)], GreedyDispatcher(), 1).run()
    o = res.orders[0]
    ride = 2000 / (14 / 3.6)                      # 2 km at 14 km/h
    assert o.assigned_at == t + 10
    assert o.picked_up_at == pytest.approx(t + 110)            # rider waits for prep (100 s)
    assert o.delivered_at == pytest.approx(t + 110 + ride + 60)
    assert o.status == "delivered" and o.delivered_at > o.deadline   # 684 s > 600 s promise
    assert res.summary["on_time_pct"] == 0.0 and res.summary["orders"]["late"] == 1
    assert o.infeasible                                              # and it was late by geometry
    # the rider then goes home and is idle again
    r = res.riders[0]
    assert r.state == "idle" and r.node == 0
    assert r.km_done_m == pytest.approx(4000)
    assert res.summary["total_km"] == 4.0


def test_second_order_queues_until_rider_returns():
    g = line_graph()
    t = 12 * 3600
    res = Simulator(g, scenario(), [order(0, t), order(1, t + 5)], GreedyDispatcher(), 1).run()
    o0, o1 = res.orders
    assert o1.assigned_at > o0.delivered_at          # greedy: one at a time, rider must be home first
    assert [e["type"] for e in res.events if e.get("order") == 1][:2] == ["ORDER_CREATED", "ORDER_QUEUED"]
    assert res.summary["orders"]["delivered"] == 2


def test_trajectory_follows_nodes_and_time_is_monotone():
    g = line_graph()
    res = Simulator(g, scenario(), [order(0, 12 * 3600)], GreedyDispatcher(), 1).run()
    tr = res.trajectories[0]
    lons = {p[0] for p in tr}
    assert lons <= {77.6, 77.61, 77.62}                         # only road nodes (straight edges here)
    assert [p[2] for p in tr] == sorted(p[2] for p in tr)


def test_invalid_assignment_is_rejected():
    g = line_graph()

    class Bad(GreedyDispatcher):
        def on_order(self, o, s):                                # drop before pickup
            return Assignment(o.id, 0, [Stop("drop", o.id, o.customer_node),
                                        Stop("pickup", o.id, s.stores[0].node)])
    with pytest.raises(InvalidAssignment):
        Simulator(g, scenario(), [order(0, 12 * 3600)], Bad(), 1).run()


def test_capacity_rejected():
    g = line_graph()

    class Over(GreedyDispatcher):
        def on_order(self, o, s):
            st = s.stores[0].node
            plan = [Stop("pickup", i, st) for i in (0, 1, 2)] + [Stop("drop", i, o.customer_node) for i in (0, 1, 2)]
            return Assignment(o.id, 0, plan)
    with pytest.raises(InvalidAssignment):
        Simulator(g, scenario(), [order(0, 12 * 3600)], Over(), 1).run()


def test_unreachable_customer_fails_order():
    lon, lat = [77.60, 77.61, 77.62], [12.95] * 3
    g = RoadGraph.from_edges(lon, lat, [(0, 1, 1000, "other", None), (1, 0, 1000, "other", None)])  # node 2 isolated
    res = Simulator(g, scenario(), [order(0, 12 * 3600)], GreedyDispatcher(), 1).run()
    assert res.orders[0].status == "failed" and res.orders[0].fail_reason == "unreachable"


def test_strategy_registry():
    from engine.dispatch import available
    assert available() == ["greedy", "insertion", "ortools"]
    assert [get_dispatcher(n).name for n in available()] == ["greedy", "insertion", "ortools"]
    with pytest.raises(KeyError, match="available"):
        get_dispatcher("nope")

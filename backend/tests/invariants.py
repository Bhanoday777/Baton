"""Post-hoc invariant checks on a SimResult (events log + trajectories + final orders)."""
import bisect
import math

from engine.graph import haversine_m

MAX_SPEED_MPS = 22 / 3.6 + 0.5   # fastest edge is 22 km/h free-flow; slack for rounding


def position_at(traj, t):
    ts = [p[2] for p in traj]
    i = bisect.bisect_right(ts, t)
    if i == 0:
        return traj[0][:2]
    if i == len(traj):
        return traj[-1][:2]
    (x0, y0, t0), (x1, y1, t1) = traj[i - 1], traj[i]
    f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
    return [x0 + (x1 - x0) * f, y0 + (y1 - y0) * f]


def check_all(res, graph):
    ev, orders = res.events, {o.id: o for o in res.orders}
    cap = {r.id: r.capacity for r in res.riders}

    # time only moves forward (events and every rider's trajectory)
    assert all(a["t"] <= b["t"] for a, b in zip(ev, ev[1:])), "event time went backwards"
    for rid, tr in res.trajectories.items():
        assert all(a[2] <= b[2] for a, b in zip(tr, tr[1:])), f"rider {rid} trajectory time went backwards"

    # a rider is never in two places: no teleporting between consecutive waypoints
    for rid, tr in res.trajectories.items():
        for a, b in zip(tr, tr[1:]):
            d = haversine_m(a[1], a[0], b[1], b[0])
            assert d <= MAX_SPEED_MPS * (b[2] - a[2]) + 2.0, f"rider {rid} jumped {d:.0f} m in {b[2]-a[2]:.1f}s"

    # every order delivered or failed exactly once, never duplicated
    for oid, o in orders.items():
        terminal = [e for e in ev if e.get("order") == oid and e["type"] in ("ORDER_DELIVERED", "ORDER_FAILED")]
        assert len(terminal) == 1, f"order {oid} has {len(terminal)} terminal events"
        assert o.status in ("delivered", "failed")
        assert (o.status == "delivered") == (terminal[0]["type"] == "ORDER_DELIVERED")
        assert sum(1 for e in ev if e.get("order") == oid and e["type"] == "ORDER_PICKED_UP") <= 1

    # pickup before drop; capacity never exceeded (replay the bag)
    bag = {rid: set() for rid in cap}
    for e in ev:
        if e["type"] == "ORDER_PICKED_UP":
            bag[e["rider"]].add(e["order"])
            assert len(bag[e["rider"]]) <= cap[e["rider"]], "capacity exceeded"
            assert e["t"] >= orders[e["order"]].ready_at - 0.01, "picked up before it was ready"
        elif e["type"] == "ORDER_DELIVERED":
            assert e["order"] in bag[e["rider"]], "dropped before pickup"
            bag[e["rider"]].discard(e["order"])
        elif e["type"] == "ORDER_FAILED" and e.get("rider") is not None:
            bag[e["rider"]].discard(e["order"])
    assert all(not b for b in bag.values()), "orders left in a bag at the end"

    # completed orders stay completed: nothing mentions an order after its terminal event
    done_at = {}
    for i, e in enumerate(ev):
        oid = e.get("order")
        if oid is not None:
            assert oid not in done_at, f"event {e['type']} for order {oid} after it was resolved"
            if e["type"] in ("ORDER_DELIVERED", "ORDER_FAILED"):
                done_at[oid] = i

    # offline / dropping-out riders get no new orders
    gone = set()
    for e in ev:
        if e["type"] == "RIDER_DROPOUT":
            gone.add(e["rider"])
        if e["type"] == "ORDER_ASSIGNED":
            assert e["rider"] not in gone, f"order assigned to dropped-out rider {e['rider']}"

    # a delivered order's rider really is at the customer when it is handed over
    for e in ev:
        if e["type"] == "ORDER_DELIVERED":
            lon, lat = position_at(res.trajectories[e["rider"]], e["t"])
            o = orders[e["order"]]
            d = haversine_m(lat, lon, graph.lat[o.customer_node], graph.lon[o.customer_node])
            assert d < 3.0, f"order {o.id} delivered {d:.1f} m from the customer"
            assert o.delivered_at >= o.picked_up_at

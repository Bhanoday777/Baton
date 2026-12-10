"""Discrete-event simulator: a heapq of events, simulated time separate from wall-clock time.

How a rider moves
-----------------
A rider is either stationary (idle / waiting at a store / handing over an order)
or walking a `Leg`: a timed list of road nodes. Every leg ends with exactly one
heap event; that event just calls `_advance`, which looks at the rider's plan and
decides what happens next (arrive at a stop, head home, go idle, go offline).
When the world changes under a moving rider (HOUR_CHANGE, a disruption, a new plan)
the leg is *truncated at the next node* - a rider always finishes the road segment
they are on - the old event is invalidated by bumping `rider.epoch`, and a
RIDER_REROUTE event re-plans from that node with the new weights.

Determinism
-----------
Events are ordered by (time, priority, insertion sequence); every random draw comes from
a numpy Generator seeded from the run seed. The only non-deterministic output is wall-clock
decision latency, which is returned separately from the summary.
"""
from __future__ import annotations

import bisect
import heapq
import math
import time
from dataclasses import dataclass, field

import numpy as np

from . import metrics
from .dispatch.base import Dispatcher, InvalidAssignment, validate_plan
from .graph import RoadGraph
from .model import (OPEN_STATUSES, Assignment, Leg, Order, Rider, SimState, Stop)
from .routing import Router
from .scenarios import Scenario, closed_edges, resolve_stores

# Same-time events are processed in this order (lower first); ties break by insertion order.
_PRIO = {
    "HOUR_CHANGE": 0, "DISRUPTION": 1, "DROPOFF_DONE": 2,
    "RIDER_ARRIVE_STORE": 3, "RIDER_ARRIVE_CUSTOMER": 3, "RIDER_IDLE": 3, "RIDER_REROUTE": 3,
    "PICKUP_READY": 4, "ORDER_CREATED": 5, "DISPATCH": 9,
}
_DRAIN_S = 3 * 3600   # after the last order is created, give up on anything still open after this long


@dataclass
class SimResult:
    scenario: str
    strategy: str
    seed: int
    summary: dict                     # deterministic
    latency: dict                     # wall-clock, NOT deterministic
    events: list[dict]
    snapshots: list[dict]
    trajectories: dict[int, list[list[float]]]   # rider id -> [[lon, lat, t], ...] (edge-level)
    orders: list[Order]
    riders: list[Rider]
    stores: list
    dispatcher_stats: dict = field(default_factory=dict)
    wall_seconds: float = 0.0
    router_cache: dict = field(default_factory=dict)


class Simulator:
    def __init__(self, graph: RoadGraph, scenario: Scenario, orders: list[Order],
                 dispatcher: Dispatcher, seed: int = 0):
        self.graph = graph
        self.scenario = scenario
        self.dispatcher = dispatcher
        self.seed = seed
        self.stores = resolve_stores(scenario, graph)
        self.router = Router(graph, scale=scenario.traffic.speed_scale)
        self.orders = {o.id: o for o in (o.fresh() for o in orders)}
        self.riders = self._make_riders()
        self.state = SimState(graph, self.router, scenario, self.stores, self.riders, self.orders)
        self.start_t = float(scenario.start_s)
        self.hard_end = float(scenario.end_s) + _DRAIN_S

        self.heap: list = []
        self._seq = 0
        self._dispatch_at: set[float] = set()
        self.events: list[dict] = []
        self.snapshots: list[dict] = []
        self.counters = metrics.LiveCounters()
        self.open: dict[int, Order] = {}          # unresolved orders, insertion ordered
        self.future_orders = len(self.orders)
        self.last_t = self.start_t        # time of the last real activity (not bookkeeping ticks)
        self._next_snap = self.start_t
        self._rng = np.random.default_rng([seed, 7])   # disruption randomness (dropout picks)
        self._closures = {i: closed_edges(graph, d) for i, d in enumerate(scenario.disruptions)
                          if d.type == "road_closure"}
        self._active_closures: set[int] = set()
        self._fracs_cache: dict[int, list[float]] = {}
        self.latency_ms = {"on_order": [], "on_tick": [], "prepare": []}

    # ------------------------------------------------------------------ setup
    def _make_riders(self) -> list[Rider]:
        riders: list[Rider] = []
        per_store = self.scenario.riders_per_store()
        for s in self.stores:
            for _ in range(per_store[s.key]):
                r = Rider(len(riders), s.id, s.node, self.scenario.fleet.capacity, s.node,
                          state_since=float(self.scenario.start_s))
                r.traj.append([float(self.graph.lon[s.node]), float(self.graph.lat[s.node]),
                               float(self.scenario.start_s)])
                riders.append(r)
        return riders

    def _push(self, t: float, typ: str, data=None) -> None:
        self._seq += 1
        heapq.heappush(self.heap, (t, _PRIO[typ], self._seq, typ, data))

    def _push_dispatch(self, t: float) -> None:
        if t not in self._dispatch_at:         # one DISPATCH per instant is enough
            self._dispatch_at.add(t)
            self._push(t, "DISPATCH")

    def _log(self, t: float, typ: str, **kw) -> None:
        self.events.append({"t": round(t, 2), "type": typ, **kw})

    # ------------------------------------------------------------------ main loop
    def run(self) -> SimResult:
        wall0 = time.perf_counter()
        for o in sorted(self.orders.values(), key=lambda o: o.id):
            self._push(o.created_at, "ORDER_CREATED", o.id)
        self._push((int(self.start_t // 3600) + 1) * 3600.0, "HOUR_CHANGE")
        for i, d in enumerate(self.scenario.disruptions):
            self._push(float(d.start), "DISRUPTION", (i, "start"))
            if getattr(d, "end", None) is not None:
                self._push(float(d.end), "DISRUPTION", (i, "end"))
        if self.dispatcher.tick_interval:
            self._push_dispatch(self.start_t + self.dispatcher.tick_interval)

        self.state.t = self.start_t
        self._prepare()
        handlers = {
            "ORDER_CREATED": lambda t, d: self._on_order_created(d, t),
            "DISPATCH": lambda t, d: self._on_dispatch(t),
            "RIDER_ARRIVE_STORE": lambda t, d: self._on_leg_end(*d, t),
            "RIDER_ARRIVE_CUSTOMER": lambda t, d: self._on_leg_end(*d, t),
            "RIDER_IDLE": lambda t, d: self._on_leg_end(*d, t),
            "RIDER_REROUTE": lambda t, d: self._on_leg_end(*d, t),
            "PICKUP_READY": lambda t, d: self._on_pickup_ready(*d, t),
            "DROPOFF_DONE": lambda t, d: self._on_dropoff_done(*d, t),
            "HOUR_CHANGE": lambda t, d: self._on_hour_change(t),
            "DISRUPTION": lambda t, d: self._on_disruption(*d, t),
        }
        while self.heap:
            t, _, _, typ, data = heapq.heappop(self.heap)
            if t > self.hard_end:
                break
            self._snapshots_until(t)
            self.state.t = t
            if typ == "DISPATCH":
                self._dispatch_at.discard(t)
            handlers[typ](t, data)
        return self._finish(wall0)

    def _pending_work(self) -> bool:
        return self.future_orders > 0 or bool(self.open)

    # ------------------------------------------------------------------ order events
    def _on_order_created(self, oid: int, t: float) -> None:
        o = self.orders[oid]
        self.last_t = max(self.last_t, t)
        self.future_orders -= 1
        self.open[oid] = o
        self.counters.order_created()
        self._log(t, "ORDER_CREATED", order=oid, store=o.store_id, zone=o.zone, deadline=o.deadline)
        hour = self.state.hour
        if o.store_id in self.state.closed_stores:             # store outage: re-home the order
            cands = []
            for s in self.stores:
                if s.id not in self.state.closed_stores:
                    cands.append((self.router.route(s.node, o.customer_node, hour)[0], s.id))
            if not cands:
                return self._fail_order(o, t, "no_open_store")
            new = min(cands)[1]
            self._log(t, "ORDER_REHOMED", order=oid, from_store=o.store_id, to_store=new)
            o.store_id = new
        trip = self.router.route(self.stores[o.store_id].node, o.customer_node, hour)[0]
        if math.isinf(trip):
            return self._fail_order(o, t, "unreachable")
        # Best case: a rider is already at the store, so only prep + the ride + hand-over remain.
        o.infeasible = max(t, o.ready_at) + trip + o.service_s > o.deadline
        a = self._timed("on_order", self.dispatcher.on_order, o, self.state)
        if a is None:
            self._queue(o, t)
        else:
            self._apply([a], t)
        self._risk_scan(t)

    def _queue(self, o: Order, t: float) -> None:
        o.status, o.rider_id = "queued", None
        if o.id not in self.state.queue:
            self.state.queue.append(o.id)
        self._log(t, "ORDER_QUEUED", order=o.id)

    def _on_dispatch(self, t: float) -> None:
        if self.state.queue or self.dispatcher.tick_interval:
            assigns = self._timed("on_tick", self.dispatcher.on_tick, self.state)
            if assigns:
                self._apply(assigns, t)
        self._risk_scan(t)
        if self.dispatcher.tick_interval and self._pending_work():
            self._push_dispatch(t + self.dispatcher.tick_interval)

    def _prepare(self) -> None:
        """Optional dispatcher hook: pre-compute things that depend only on the hour bucket / closed roads.

        Called at the start, at every HOUR_CHANGE and after every DISRUPTION. Its wall time is
        recorded separately (`latency["prepare"]`) and is not part of any decision latency.
        """
        fn = getattr(self.dispatcher, "prepare", None)
        if fn is not None:
            self._timed("prepare", fn, self.state)

    def _timed(self, key: str, fn, *args):
        t0 = time.perf_counter()
        out = fn(*args)
        self.latency_ms[key].append((time.perf_counter() - t0) * 1000.0)
        return out

    # ------------------------------------------------------------------ applying decisions
    def _apply(self, assigns: list[Assignment], t: float) -> None:
        touched: set[int] = set()
        maybe_orphaned: list[tuple[int, int]] = []     # (order id, rider that used to hold it)
        for a in assigns:
            r = self.riders[a.rider_id]
            o = self.orders.get(a.order_id)
            if o is None or o.status not in ("created", "queued", "assigned"):
                raise InvalidAssignment(f"order {a.order_id} cannot be (re)assigned (status {getattr(o, 'status', None)})")
            if not any(s.order_id == a.order_id and s.kind == "pickup" for s in a.plan):
                raise InvalidAssignment(f"plan for rider {r.id} lacks pickup of order {a.order_id}")
            validate_plan(self.state, r, a.plan)
            old_pickups = {s.order_id for s in r.plan if s.kind == "pickup"}
            new_pickups = {s.order_id for s in a.plan if s.kind == "pickup"}
            for oid in new_pickups:                       # orders moving from another rider
                oo = self.orders[oid]
                if oo.status == "assigned" and oo.rider_id not in (None, r.id):
                    prev = self.riders[oo.rider_id]
                    if prev.locked is not None and prev.locked.order_id == oid:
                        raise InvalidAssignment(f"order {oid} is in progress at rider {prev.id}")
                    prev.plan = [s for s in prev.plan if s.order_id != oid]
                    touched.add(prev.id)
            for oid in old_pickups - new_pickups:
                maybe_orphaned.append((oid, r.id))
            r.plan = list(a.plan)
            for oid in new_pickups:
                oo = self.orders[oid]
                oo.status, oo.rider_id = "assigned", r.id
                if oo.assigned_at is None:
                    oo.assigned_at = t
                if oid in self.state.queue:
                    self.state.queue.remove(oid)
            touched.add(r.id)
            self._log(t, "ORDER_ASSIGNED", order=o.id, rider=r.id, at_risk=a.at_risk,
                      eta=None if a.eta is None else round(a.eta, 1), plan=len(a.plan))
            if a.at_risk:
                self._flag_at_risk(o, t, "dispatcher")
        for oid, rid in maybe_orphaned:                    # dropped from a plan and not placed elsewhere
            oo = self.orders[oid]
            if oo.status == "assigned" and oo.rider_id == rid:
                self._log(t, "ORDER_REQUEUED", order=oid, from_rider=rid)
                self._queue(oo, t)
        for rid in sorted(touched):
            self._wake(self.riders[rid], t)
        if any(self.orders[oid].status == "queued" for oid, _ in maybe_orphaned):
            self._push_dispatch(t)

    def _flag_at_risk(self, o: Order, t: float, reason: str) -> None:
        if not o.at_risk:
            o.at_risk = True
            self._log(t, "ORDER_AT_RISK", order=o.id, reason=reason)

    def _risk_scan(self, t: float) -> None:
        """Flag open orders that cannot make the promise even in the best case (strategy-neutral)."""
        hour = self.state.hour
        for o in self.open.values():
            if o.at_risk:
                continue
            if o.status in ("created", "queued"):
                cost = self.router.route(self.stores[o.store_id].node, o.customer_node, hour)[0]
                if max(t, o.ready_at) + cost + o.service_s > o.deadline:
                    self._flag_at_risk(o, t, "queue")
            elif t > o.deadline:
                self._flag_at_risk(o, t, "overdue")

    def _fail_order(self, o: Order, t: float, reason: str) -> None:
        if o.status in ("delivered", "failed"):
            return
        if o.rider_id is not None:
            r = self.riders[o.rider_id]
            r.plan = [s for s in r.plan if s.order_id != o.id]
            if o.id in r.bag:
                r.bag.remove(o.id)
            if r.locked is not None and r.locked.order_id == o.id:
                r.locked = None
                r.epoch += 1
        rider = o.rider_id
        o.status, o.fail_reason = "failed", reason
        if o.id in self.state.queue:
            self.state.queue.remove(o.id)
        self.open.pop(o.id, None)
        self.counters.order_failed()
        self._log(t, "ORDER_FAILED", order=o.id, rider=rider, reason=reason)

    # ------------------------------------------------------------------ rider logic
    def _set_state(self, r: Rider, st: str, t: float) -> None:
        if r.state == st:
            return
        r.state_time[r.state] = r.state_time.get(r.state, 0.0) + (t - r.state_since)
        r.state, r.state_since = st, t
        self._log(t, "RIDER_STATE", rider=r.id, state=st)

    def _wake(self, r: Rider, t: float) -> None:
        """The rider's plan changed: act on it now (stationary) or at the next node (moving)."""
        if r.state == "offline":
            return
        if r.leg is not None:
            self._truncate_leg(r, t)
            return
        if r.locked is not None:
            if r.plan and r.plan[0] == r.locked:
                return                                       # in-progress stop is unchanged
            r.locked = None
            r.epoch += 1                                     # cancels PICKUP_READY / DROPOFF_DONE
        self._advance(r, t)

    def _advance(self, r: Rider, t: float) -> None:
        """Rider is stationary at r.node at time t: decide what it does next."""
        while True:
            if not r.plan:
                r.locked = None
                if r.offline_pending:
                    return self._go_offline(r, t)
                if r.node == r.home_node or not self._start_leg(r, r.home_node, t, "returning"):
                    return self._become_idle(r, t)           # home, or home unreachable: wait here
                return
            stop = r.plan[0]
            if r.node == stop.node:
                return self._arrive(r, stop, t)
            if self._start_leg(r, stop.node, t, "to_store" if stop.kind == "pickup" else "delivering"):
                return
            self._fail_order(self.orders[stop.order_id], t, "unreachable")

    def _become_idle(self, r: Rider, t: float) -> None:
        was = r.state
        self._set_state(r, "idle", t)
        if was != "idle":
            self._log(t, "RIDER_IDLE", rider=r.id)
            self._push_dispatch(t)

    def _go_offline(self, r: Rider, t: float) -> None:
        self._set_state(r, "offline", t)
        r.offline_at = t
        self._log(t, "RIDER_OFFLINE", rider=r.id)

    def _arrive(self, r: Rider, stop: Stop, t: float) -> None:
        o = self.orders[stop.order_id]
        if stop.kind == "pickup":
            self._log(t, "RIDER_ARRIVE_STORE", rider=r.id, order=o.id, store=o.store_id)
            if t >= o.ready_at:
                self._do_pickup(r, o, t)
            else:
                r.locked = stop
                self._set_state(r, "waiting_pickup", t)
                self._push(o.ready_at, "PICKUP_READY", (r.id, r.epoch))
        else:
            self._log(t, "RIDER_ARRIVE_CUSTOMER", rider=r.id, order=o.id)
            r.locked = stop
            self._set_state(r, "delivering", t)
            self._push(t + o.service_s, "DROPOFF_DONE", (r.id, r.epoch))

    def _on_pickup_ready(self, rid: int, epoch: int, t: float) -> None:
        r = self.riders[rid]
        if r.epoch != epoch or r.locked is None or r.locked.kind != "pickup":
            return
        self.last_t = max(self.last_t, t)
        self._do_pickup(r, self.orders[r.locked.order_id], t)

    def _do_pickup(self, r: Rider, o: Order, t: float) -> None:
        r.plan.pop(0)
        r.locked = None
        r.bag.append(o.id)
        o.status, o.picked_up_at = "picked_up", t
        self._log(t, "ORDER_PICKED_UP", order=o.id, rider=r.id, bag=len(r.bag))
        self._advance(r, t)

    def _on_dropoff_done(self, rid: int, epoch: int, t: float) -> None:
        r = self.riders[rid]
        if r.epoch != epoch or r.locked is None or r.locked.kind != "drop":
            return
        self.last_t = max(self.last_t, t)
        o = self.orders[r.locked.order_id]
        r.plan.pop(0)
        r.locked = None
        r.bag.remove(o.id)
        o.status, o.delivered_at = "delivered", t
        self.open.pop(o.id, None)
        self.counters.order_delivered(o)
        self._log(t, "ORDER_DELIVERED", order=o.id, rider=r.id, on_time=t <= o.deadline,
                  minutes=round((t - o.created_at) / 60.0, 2))
        self._advance(r, t)

    # ---- legs -----------------------------------------------------------
    def _start_leg(self, r: Rider, dst: int, t: float, label: str) -> bool:
        hour = self.state.hour
        cost, path = self.router.route(r.node, dst, hour)
        if math.isinf(cost):
            return False
        w = self.graph.weights(hour, self.router.scale)
        edges, t_nodes = [], [t]
        for a, b in zip(path, path[1:]):
            e = self.graph.best_edge(a, b, w, self.router.closed)
            edges.append(e)
            t_nodes.append(t_nodes[-1] + w[e])
        r.leg = Leg(list(path), edges, t_nodes)
        self._record(r, self.graph.lon[path[0]], self.graph.lat[path[0]], t)
        for i, e in enumerate(edges):
            pts, fr = self.graph.edge_geom[e], self._fractions(e)
            t0, t1 = t_nodes[i], t_nodes[i + 1]
            for j in range(1, len(pts) - 1):
                self._record(r, pts[j][0], pts[j][1], t0 + (t1 - t0) * fr[j])
            self._record(r, pts[-1][0], pts[-1][1], t1)       # exact node time, no float drift
        self._set_state(r, label, t)
        typ = {"to_store": "RIDER_ARRIVE_STORE", "delivering": "RIDER_ARRIVE_CUSTOMER",
               "returning": "RIDER_IDLE"}[label]
        self._push(r.leg.end_t, typ, (r.id, r.epoch))
        return True

    def _truncate_leg(self, r: Rider, t: float) -> None:
        """End the current leg at the next node and schedule a re-plan from there."""
        leg = r.leg
        i = bisect.bisect_left(leg.t_nodes, t)
        if i >= len(leg.nodes) - 1:
            return                                    # already finishing at its last node
        leg.nodes, leg.edges, leg.t_nodes = leg.nodes[: i + 1], leg.edges[:i], leg.t_nodes[: i + 1]
        r.epoch += 1
        tn = leg.t_nodes[i]
        while r.traj and r.traj[-1][2] > tn:          # drop waypoints beyond the cut node
            r.traj.pop()
        self._push(tn, "RIDER_REROUTE", (r.id, r.epoch))

    def _on_leg_end(self, rid: int, epoch: int, t: float) -> None:
        r = self.riders[rid]
        if r.epoch != epoch or r.leg is None:
            return
        self.last_t = max(self.last_t, t)
        leg = r.leg
        r.node = leg.nodes[-1]
        r.km_done_m += sum(self.graph.length_m[e] for e in leg.edges)
        r.leg = None
        self._advance(r, t)

    def _record(self, r: Rider, lon: float, lat: float, t: float) -> None:
        p = r.traj[-1] if r.traj else None
        if p is None or p[0] != lon or p[1] != lat or p[2] != t:
            r.traj.append([float(lon), float(lat), t])

    def _fractions(self, e: int) -> list[float]:
        """Cumulative fraction of an edge's length at each geometry point (for time interpolation)."""
        fr = self._fracs_cache.get(e)
        if fr is None:
            pts = self.graph.edge_geom[e]
            k = math.cos(math.radians(pts[0][1]))
            acc, d = [0.0], 0.0
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                d += math.hypot((x1 - x0) * k, y1 - y0)
                acc.append(d)
            fr = [a / d if d > 0 else i / (len(pts) - 1) for i, a in enumerate(acc)]
            self._fracs_cache[e] = fr
        return fr

    # ------------------------------------------------------------------ world events
    def _on_hour_change(self, t: float) -> None:
        """New simulated traffic multipliers: re-route every moving rider, let the strategy re-plan."""
        self._log(t, "HOUR_CHANGE", hour=int(t // 3600) % 24)
        self._prepare()
        for r in self.riders:
            if r.leg is not None:
                self._truncate_leg(r, t)
        self._push_dispatch(t)
        if self._pending_work():
            self._push(t + 3600.0, "HOUR_CHANGE")

    def _on_disruption(self, idx: int, phase: str, t: float) -> None:
        d = self.scenario.disruptions[idx]
        if d.type == "store_outage":
            sid = next(s.id for s in self.stores if s.key == d.store)
            (self.state.closed_stores.add if phase == "start" else self.state.closed_stores.discard)(sid)
            self._log(t, "DISRUPTION", kind=f"store_outage_{phase}", store=sid)
        elif d.type == "road_closure":
            (self._active_closures.add if phase == "start" else self._active_closures.discard)(idx)
            closed = frozenset().union(*(self._closures[i] for i in self._active_closures)) \
                if self._active_closures else frozenset()
            self.router.set_closed(closed)                # bumps the cache version: no stale routes
            self._log(t, "DISRUPTION", kind=f"road_closure_{phase}", edges=len(self._closures[idx]),
                      label=d.label)
            for r in self.riders:
                if r.leg is not None:
                    self._truncate_leg(r, t)
        elif d.type == "rider_dropout" and phase == "start":
            online = [r.id for r in self.riders if r.online]
            n = min(d.count, max(len(online) - 1, 0))      # never take the last rider offline
            picked = sorted(int(x) for x in self._rng.choice(online, size=n, replace=False)) if n else []
            self._log(t, "DISRUPTION", kind="rider_dropout", riders=picked)
            for rid in picked:
                self._dropout(self.riders[rid], t)
        self._prepare()
        self._push_dispatch(t)

    def _dropout(self, r: Rider, t: float) -> None:
        """Rider leaves: unpicked orders go back to the queue; bag orders are still delivered."""
        r.offline_pending = True
        self._log(t, "RIDER_DROPOUT", rider=r.id)
        keep, requeue = [], []
        for s in r.plan:
            if s.order_id in r.bag:
                keep.append(s)
            elif s.kind == "pickup":
                requeue.append(s.order_id)
        r.plan = keep
        for oid in requeue:
            self._log(t, "ORDER_REQUEUED", order=oid, from_rider=r.id)
            self._queue(self.orders[oid], t)
        self._wake(r, t)
        if requeue:
            self._push_dispatch(t)

    # ------------------------------------------------------------------ snapshots & finish
    def _km_at(self, t: float) -> float:
        total = 0.0
        for r in self.riders:
            total += r.km_done_m
            leg = r.leg
            if leg is not None:
                for i, e in enumerate(leg.edges):
                    t0, t1 = leg.t_nodes[i], leg.t_nodes[i + 1]
                    if t1 <= t:
                        total += self.graph.length_m[e]
                    elif t0 < t:
                        total += self.graph.length_m[e] * (t - t0) / (t1 - t0)
                        break
                    else:
                        break
        return total / 1000.0

    def _snapshot(self, t: float) -> None:
        at_risk = sum(1 for o in self.open.values() if o.at_risk)
        self.snapshots.append(metrics.snapshot(
            t, self.counters, self.riders, len(self.state.queue), len(self.open), at_risk, self._km_at(t)))

    def _snapshots_until(self, t: float) -> None:
        while self._next_snap <= t:
            self._snapshot(self._next_snap)
            self._next_snap += 60.0

    def _finish(self, wall0: float) -> SimResult:
        end_t = self.last_t
        for o in list(self.open.values()):                 # nothing can serve these any more
            self._fail_order(o, max(end_t, self.state.t), "unserved")   # never log a time in the past
        self._snapshots_until(end_t)
        self._snapshot(end_t)
        for r in self.riders:
            r.state_time[r.state] = r.state_time.get(r.state, 0.0) + (end_t - r.state_since)
            r.state_since = end_t
            if r.leg is None:
                self._record(r, self.graph.lon[r.node], self.graph.lat[r.node], end_t)
        orders = [self.orders[i] for i in sorted(self.orders)]
        summary = metrics.summarize(
            scenario=self.scenario.name, strategy=self.dispatcher.name, seed=self.seed, orders=orders,
            riders=self.riders, snapshots=self.snapshots, start_t=self.start_t, end_t=end_t)
        latency = {"on_order": metrics.latency_stats(self.latency_ms["on_order"]),
                   "on_tick": metrics.latency_stats(self.latency_ms["on_tick"]),
                   "prepare": metrics.latency_stats(self.latency_ms["prepare"])}
        traj = {r.id: [[round(p[0], 6), round(p[1], 6), round(p[2], 2)] for p in r.traj] for r in self.riders}
        return SimResult(
            self.scenario.name, self.dispatcher.name, self.seed, summary, latency, self.events, self.snapshots,
            traj, orders, self.riders, self.stores, self.dispatcher.stats(),
            time.perf_counter() - wall0,
            {"hits": self.router.hits, "misses": self.router.misses})

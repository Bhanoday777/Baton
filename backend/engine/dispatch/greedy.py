"""Greedy baseline: the nearest idle rider *at the order's store* takes it, else it waits in the queue.

"At the store" means riders whose home is the order's store (idle riders wait at their home store);
riders of other stores are never pulled across town - except when *no* rider of that store is online
(all dropped out), in which case the nearest idle rider from anywhere may serve it rather than strand the order. "Nearest" is by travel time, which only matters
if a rider is idle away from home (home unreachable after a closure).
One order per trip on purpose: this is the naive baseline that `insertion` has to beat,
so it never batches orders and never uses spare bag capacity.
Complexity per decision: O(R) cached route lookups.
"""
from __future__ import annotations

import math

from ..model import Assignment, Order, SimState, Stop


class GreedyDispatcher:
    name = "greedy"
    tick_interval = None   # event-driven: re-dispatch happens when a rider frees up

    def on_order(self, order: Order, state: SimState) -> Assignment | None:
        return self._assign(order, state, taken=set())

    def on_tick(self, state: SimState) -> list[Assignment]:
        out: list[Assignment] = []
        taken: set[int] = set()
        for oid in list(state.queue):               # FIFO: oldest order first
            a = self._assign(state.orders[oid], state, taken)
            if a is not None:
                taken.add(a.rider_id)
                out.append(a)
        return out

    def stats(self) -> dict:
        return {}

    # ------------------------------------------------------------------
    def _assign(self, order: Order, state: SimState, taken: set[int]) -> Assignment | None:
        store = state.stores[order.store_id]
        hour = state.hour
        best, best_cost = None, math.inf
        covered = any(r.online and r.home_store_id == order.store_id for r in state.riders)
        for r in state.idle_riders():               # riders iterate in id order -> ties go to lowest id
            if r.id in taken or (covered and r.home_store_id != order.store_id):
                continue
            cost, _ = state.router.route(r.node, store.node, hour)
            if cost < best_cost:
                best, best_cost = r, cost
        if best is None:
            return None
        trip, _ = state.router.route(store.node, order.customer_node, hour)
        arrive = state.t + best_cost
        eta = max(arrive, order.ready_at) + trip + order.service_s
        plan = [Stop("pickup", order.id, store.node), Stop("drop", order.id, order.customer_node)]
        return Assignment(order.id, best.id, plan, at_risk=eta > order.deadline, eta=eta)

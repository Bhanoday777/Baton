"""A deliberately erratic dispatcher: random riders, random plan positions, random re-plans.

It exists to stress the simulator's multi-stop machinery (truncating legs, locked stops,
re-queueing) long before the real insertion dispatcher exists. It is not a strategy.
"""
import random

from engine.dispatch.base import InvalidAssignment, validate_plan
from engine.model import Assignment, Stop


class ChaosDispatcher:
    name = "chaos"
    tick_interval = 120.0

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def stats(self):
        return {}

    def _try(self, order, rider, state):
        lo = 1 if rider.locked is not None else 0
        plan = list(rider.plan)
        p = self.rng.randint(lo, len(plan))
        plan.insert(p, Stop("pickup", order.id, state.stores[order.store_id].node))
        d = self.rng.randint(p + 1, len(plan))
        plan.insert(d, Stop("drop", order.id, order.customer_node))
        try:
            validate_plan(state, rider, plan)
        except InvalidAssignment:
            return None
        return Assignment(order.id, rider.id, plan)

    def _assign(self, order, state):
        riders = [r for r in state.riders if r.online]
        self.rng.shuffle(riders)
        for r in riders[:4]:
            a = self._try(order, r, state)
            if a:
                return a
        return None

    def on_order(self, order, state):
        return None if self.rng.random() < 0.15 else self._assign(order, state)

    def on_tick(self, state):
        out, used = [], set()
        for oid in list(state.queue):
            a = self._assign(state.orders[oid], state)
            if a and a.rider_id not in used:      # one plan change per rider per tick keeps plans consistent
                used.add(a.rider_id)
                out.append(a)
        # sometimes move an unpicked order to another rider (re-plan)
        movable = [o for o in state.orders.values() if o.status == "assigned"]
        if movable and not out and self.rng.random() < 0.5:
            o = self.rng.choice(movable)
            src = state.riders[o.rider_id]
            if src.locked is None or src.locked.order_id != o.id:
                a = self._assign(o, state)
                if a and a.rider_id != src.id:
                    out.append(a)
        return out

"""The dispatcher interface and the plan validity rules every strategy must respect."""
from __future__ import annotations

from typing import Protocol

from ..model import Assignment, Order, Rider, SimState, Stop


class InvalidAssignment(Exception):
    """A dispatcher returned a decision that breaks a hard rule (a dispatcher bug)."""


class Dispatcher(Protocol):
    """One strategy. The simulator owns time, riders and the queue; the dispatcher only decides.

    on_order: called once per new order. Return an Assignment, or None to queue it.
              Must be fast (it is timed; this is the "decision latency").
    on_tick:  called when a rider becomes free, at hour changes and disruptions,
              and every `tick_interval` sim-seconds if set. Return assignments for
              queued orders (or a full re-plan).
    """
    name: str
    tick_interval: float | None

    def on_order(self, order: Order, state: SimState) -> Assignment | None: ...
    def on_tick(self, state: SimState) -> list[Assignment]: ...
    def stats(self) -> dict: ...


def validate_plan(state: SimState, rider: Rider, plan: list[Stop]) -> None:
    """Raise InvalidAssignment unless `plan` is a legal remaining plan for `rider`.

    Rules: pickup before drop, each stop at most once, pickup at the order's store
    and drop at its customer, bag orders keep their drop, the load never exceeds
    capacity, and the in-progress stop stays first.
    """
    if not rider.online:
        raise InvalidAssignment(f"rider {rider.id} is offline / dropping out")
    if rider.locked is not None and (not plan or plan[0] != rider.locked):
        raise InvalidAssignment(f"rider {rider.id} must keep in-progress stop {rider.locked} first")
    bag = set(rider.bag)
    seen_pickup: set[int] = set()
    seen_drop: set[int] = set()
    load = len(bag)
    for s in plan:
        o = state.orders.get(s.order_id)
        if o is None or o.status in ("delivered", "failed"):
            raise InvalidAssignment(f"order {s.order_id} is not open")
        if s.kind == "pickup":
            if s.order_id in bag or s.order_id in seen_pickup or o.status == "picked_up":
                raise InvalidAssignment(f"order {s.order_id} picked up twice")
            if s.node != state.stores[o.store_id].node:
                raise InvalidAssignment(f"pickup of order {s.order_id} is not at its store")
            seen_pickup.add(s.order_id)
            load += 1
            if load > rider.capacity:
                raise InvalidAssignment(f"rider {rider.id} over capacity ({load}>{rider.capacity})")
        elif s.kind == "drop":
            if s.order_id in seen_drop:
                raise InvalidAssignment(f"order {s.order_id} dropped twice")
            if s.order_id not in bag and s.order_id not in seen_pickup:
                raise InvalidAssignment(f"order {s.order_id} dropped before pickup")
            if s.node != o.customer_node:
                raise InvalidAssignment(f"drop of order {s.order_id} is not at its customer")
            seen_drop.add(s.order_id)
            load -= 1
        else:
            raise InvalidAssignment(f"unknown stop kind {s.kind!r}")
    if not bag <= seen_drop:
        raise InvalidAssignment(f"rider {rider.id} plan drops no order {sorted(bag - seen_drop)} from its bag")
    if seen_pickup != seen_drop - bag:
        raise InvalidAssignment("every pickup needs exactly one matching drop")

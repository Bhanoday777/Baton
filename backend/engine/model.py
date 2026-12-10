"""Plain data types shared by the simulator and the dispatchers.

Times are SIMULATED seconds since midnight (08:00 == 28800). Nothing in here
does any routing; it is just state.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

RIDER_STATES = ("idle", "to_store", "waiting_pickup", "delivering", "returning", "offline")
BUSY_STATES = ("to_store", "waiting_pickup", "delivering", "returning")
OPEN_STATUSES = ("created", "queued", "assigned", "picked_up")
PROMISE_S = 600.0       # the 10-minute promise
SERVICE_S = 60.0        # drop-off service time


@dataclass(frozen=True)
class Store:
    id: int
    key: str
    name: str
    lat: float
    lon: float
    node: int


@dataclass
class Order:
    id: int
    created_at: float
    deadline: float
    store_id: int
    customer_node: int
    zone: str
    prep_s: float
    service_s: float = SERVICE_S
    # --- mutable run state ---
    status: str = "created"      # created | queued | assigned | picked_up | delivered | failed
    rider_id: int | None = None
    original_store_id: int | None = None
    assigned_at: float | None = None
    picked_up_at: float | None = None
    delivered_at: float | None = None
    fail_reason: str | None = None
    at_risk: bool = False        # ever flagged as projected-late
    infeasible: bool = False     # cannot meet the promise even with a rider waiting at the store

    @property
    def ready_at(self) -> float:
        """When the store has finished preparing the order (prep starts at creation)."""
        return self.created_at + self.prep_s

    def fresh(self) -> "Order":
        """Copy with run state reset, so one generated day can feed several strategies."""
        sid = self.original_store_id if self.original_store_id is not None else self.store_id
        return Order(self.id, self.created_at, self.deadline, sid, self.customer_node,
                     self.zone, self.prep_s, self.service_s, original_store_id=sid)


@dataclass(frozen=True)
class Stop:
    kind: str       # "pickup" (at the order's store) | "drop" (at the customer)
    order_id: int
    node: int


@dataclass
class Assignment:
    """A dispatcher decision: rider `rider_id` gets `plan` as its full remaining stop list.

    `plan` must contain the new order's pickup and drop (pickup first), keep every
    order already in the rider's bag (their drops), and keep the rider's
    in-progress stop (`rider.locked`) first. The simulator validates all of this.
    """
    order_id: int
    rider_id: int
    plan: list[Stop]
    at_risk: bool = False
    eta: float | None = None     # projected delivery time of `order_id`, if the dispatcher knows
    note: str = ""


@dataclass
class Leg:
    """A timed walk along road nodes: t_nodes[i] is the arrival time at nodes[i]."""
    nodes: list[int]
    edges: list[int]
    t_nodes: list[float]

    @property
    def end_t(self) -> float:
        return self.t_nodes[-1]


@dataclass
class Rider:
    id: int
    home_store_id: int
    home_node: int
    capacity: int
    node: int                      # node the rider is at / last left (valid when leg is None)
    state: str = "idle"
    plan: list[Stop] = field(default_factory=list)
    bag: list[int] = field(default_factory=list)       # picked-up, undelivered order ids
    leg: Leg | None = None
    epoch: int = 0                 # bumped whenever the pending rider event becomes stale
    locked: Stop | None = None     # stop in progress (waiting at store / handing over)
    offline_pending: bool = False  # dropout announced; finishing bag deliveries first
    traj: list[list[float]] = field(default_factory=list)   # [lon, lat, t]
    km_done_m: float = 0.0
    state_time: dict = field(default_factory=dict)
    state_since: float = 0.0
    offline_at: float | None = None

    @property
    def online(self) -> bool:
        return self.state != "offline" and not self.offline_pending

    def next_free(self, t: float) -> tuple[int, float]:
        """(node, time) at which the rider can next be re-planned.

        Stationary riders: (their node, now). Moving riders must finish the edge
        they are on, so: (head node of that edge, arrival time).
        """
        if self.leg is None:
            return self.node, t
        i = min(bisect.bisect_left(self.leg.t_nodes, t), len(self.leg.nodes) - 1)
        return self.leg.nodes[i], self.leg.t_nodes[i]


@dataclass
class SimState:
    """What a dispatcher may read. Treat as read-only; return Assignments instead."""
    graph: object
    router: object
    scenario: object
    stores: list[Store]
    riders: list[Rider]
    orders: dict[int, Order]
    queue: list[int] = field(default_factory=list)      # queued order ids, FIFO
    t: float = 0.0
    closed_stores: set[int] = field(default_factory=set)

    @property
    def hour(self) -> int:
        return int(self.t // 3600) % 24

    def idle_riders(self) -> list[Rider]:
        return [r for r in self.riders if r.state == "idle" and not r.plan and r.online]

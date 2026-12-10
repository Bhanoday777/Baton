"""OR-Tools reference: every `interval` sim-seconds, re-solve all not-yet-picked-up orders at once.

The model (a pickup-and-delivery problem with capacities and time windows):
  * vehicles    = online riders; each starts where it can next be re-planned (see Rider.next_free)
                  at that time, with its current bag as initial load, and ends anywhere (dummy end node)
  * nodes       = pickup + drop per unpicked order, plus one drop per order already in a bag
                  (bag drops are pinned to the rider that holds the bag)
  * arc cost    = travel seconds (same oracle and hour bucket as `insertion`)
  * capacity    = bag size, via a load dimension (+1 pickup, -1 drop)
  * time        = "Time" dimension: a pickup cannot start before the order is ready (waiting allowed),
                  a drop takes the order's service time, and each drop has a SOFT deadline:
                  every second past it costs LAMBDA (the same weight `insertion` uses, so both
                  strategies minimise the same objective: riding time + LAMBDA x lateness)
  * every order must be served (dropping one costs a huge penalty, used only if capacity forbids it)
The previous plans are fed to the solver as the starting solution, so a re-solve refines the plan
rather than re-inventing it, then guided local search runs until the time limit.

In-progress stops (a rider waiting at a store or handing over) stay first in that rider's route, and
orders in progress are never moved, which the simulator would reject.

Honest status reporting: every solve records OR-Tools' own routing status and the wall time, and
classifies it as
  optimal       the solver reports a proof (ROUTING_OPTIMAL). The routing solver almost never does.
  time_limited  a solution was found but the search was cut off by the time limit before it reached a
                local optimum (ROUTING_PARTIAL_SUCCESS_LOCAL_OPTIMUM_NOT_REACHED)
  feasible      a solution was found and the search ended by itself at a local optimum
                (ROUTING_SUCCESS). A local optimum is NOT a proof of optimality.
  no_solution   nothing found (infeasible / timeout without a solution): the current plans stay in place
Nothing here is ever called "optimal" unless the solver says so.

Search settings: PARALLEL_CHEAPEST_INSERTION to repair the warm start, then GREEDY_DESCENT local search
under a 1 s wall-clock limit. Guided local search (the usual "use the whole budget" choice) was tried: on
the same instances it ended every solve on the time limit (so the whole run became wall-clock dependent
and 4x slower) and produced the same dispatch results; see docs/decisions.md. `metaheuristic=` selects it.

Determinism: a descent that reaches its local optimum is deterministic, so the run is too. Only solves
classified `time_limited` can differ between two runs; their count is reported with every result.
"""
from __future__ import annotations

import time

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from ..metrics import percentile
from ..model import Assignment, SimState, Stop
from .insertion import LAMBDA
from .travel import TravelTimes

_STATUS = {0: "not_solved", 1: "success", 2: "partial_local_optimum_not_reached", 3: "fail", 4: "fail_timeout",
           5: "invalid", 6: "infeasible", 7: "optimal"}
FAR_S = 3600          # cost of a pair the model never needs (e.g. start -> someone else's drop): never used
# Unreachable (closed roads) or beyond the travel-time horizon (see travel.py): a transit this large cannot fit in
# the time dimension, so the solver can never use the arc. The order then stays queued instead of being routed
# somewhere the rider cannot go (the simulator would fail it as "unreachable").
INF_S = 10 ** 6
BIG_PENALTY = 10 ** 6
HORIZON_S = 6 * 3600  # latest relative time any node may be served


class OrToolsDispatcher:
    name = "ortools"

    def __init__(self, interval_s: float = 60.0, time_limit_s: float = 1.0, solution_limit: int = 0,
                 lam: float = LAMBDA, horizon_s: float = 900.0,
                 metaheuristic: str = "GREEDY_DESCENT", improvement_solutions: int = 0):
        self.metaheuristic = metaheuristic
        self.improvement_solutions = improvement_solutions
        self.tick_interval = interval_s
        self.interval_s = interval_s
        self.time_limit_s = time_limit_s
        self.solution_limit = solution_limit
        self.lam = lam
        self.horizon_s = horizon_s
        self._tt: TravelTimes | None = None
        self._last_solve = -1e18
        self.solves: list[dict] = []
        self.prepare_ms = 0.0

    # ------------------------------------------------------------------ interface
    def prepare(self, state: SimState) -> None:
        t0 = time.perf_counter()
        self._oracle(state).warm_stores(state.hour)
        self.prepare_ms += (time.perf_counter() - t0) * 1000.0

    def on_order(self, order, state: SimState) -> Assignment | None:
        return None            # batch strategy: the order waits in the queue for the next solve

    def on_tick(self, state: SimState) -> list[Assignment]:
        if state.t - self._last_solve < self.interval_s - 1e-6:
            return []          # event-driven wake-ups (rider idle, hour change) do not trigger extra solves
        self._last_solve = state.t
        return self._solve(state)

    def stats(self) -> dict:
        ms = [s["ms"] for s in self.solves]
        counts: dict[str, int] = {}
        for s in self.solves:
            counts[s["class"]] = counts.get(s["class"], 0) + 1
        raw: dict[str, int] = {}
        for s in self.solves:
            raw[s["status"]] = raw.get(s["status"], 0) + 1
        tt = self._tt
        return {
            "solves": len(self.solves),
            "solve_status": dict(sorted(counts.items())),
            "ortools_raw_status": dict(sorted(raw.items())),
            "solve_ms": {"p50": round(percentile(ms, 50), 2) if ms else None,
                         "p95": round(percentile(ms, 95), 2) if ms else None,
                         "max": round(max(ms), 2) if ms else None},
            "mean_orders_per_solve": round(sum(s["orders"] for s in self.solves) / len(self.solves), 2) if self.solves else 0.0,
            "max_orders_per_solve": max((s["orders"] for s in self.solves), default=0),
            "time_limit_s": self.time_limit_s,
            "solution_limit": self.solution_limit,
            "prepare_ms_total": round(self.prepare_ms, 1),
            "bounded_searches": tt.searches if tt else 0,
        }

    # ------------------------------------------------------------------ model
    def _oracle(self, state: SimState) -> TravelTimes:
        if self._tt is None:
            self._tt = TravelTimes(state.router, [s.node for s in state.stores], self.horizon_s)
        return self._tt

    def _solve(self, state: SimState) -> list[Assignment]:
        t_begin = time.perf_counter()
        t_now, hour, orders = state.t, state.hour, state.orders
        tt = self._oracle(state)
        tt.sync(hour)
        riders = [r for r in state.riders if r.online]
        if not riders:
            return []

        # ---- what each rider is committed to, and what is free to move
        free: list[int] = []                   # unpicked, movable order ids (queue first, then plans in rider order)
        seen: set[int] = set()
        for oid in state.queue:
            if oid not in seen:
                seen.add(oid)
                free.append(oid)
        veh = []                               # per vehicle: dict with start, prefix, pending drops, old route
        for r in riders:
            node0, tstart = r.next_free(t_now)
            prefix: list[Stop] = []
            load0 = len(r.bag)
            pending = [oid for oid in r.bag]
            if r.locked is not None and r.plan and r.plan[0] == r.locked:
                lk = r.locked
                o = orders[lk.order_id]
                prefix = [lk]
                if lk.kind == "pickup":        # will be picked up once ready: it is then in the bag
                    tstart = max(t_now, o.ready_at)
                    load0 += 1
                    pending.append(lk.order_id)
                else:                          # hand-over in progress: it will be gone
                    tstart = max(t_now, r.state_since + o.service_s)
                    load0 -= 1
                    pending.remove(lk.order_id)
            rest = r.plan[len(prefix):]
            for s in rest:
                if s.kind == "pickup" and s.order_id not in seen:
                    seen.add(s.order_id)
                    free.append(s.order_id)
            veh.append({"r": r, "node0": node0, "t0": tstart, "load0": load0, "prefix": prefix,
                        "pending": pending, "old": list(r.plan)})
        if not free:
            return []

        # ---- nodes: [vehicle starts] [end] [pickup, drop per free order] [bag drops]
        V = len(veh)
        node_road: list[int] = [v["node0"] for v in veh] + [-1]     # road node per index (-1 = dummy end)
        kind: list[tuple] = [("start", i) for i in range(V)] + [("end",)]
        pu_idx: dict[int, int] = {}
        dr_idx: dict[int, int] = {}
        for oid in free:
            o = orders[oid]
            pu_idx[oid] = len(node_road)
            node_road.append(state.stores[o.store_id].node)
            kind.append(("pickup", oid))
            dr_idx[oid] = len(node_road)
            node_road.append(o.customer_node)
            kind.append(("drop", oid))
        pend_idx: dict[int, tuple[int, int]] = {}    # order id -> (index, vehicle)
        for vi, v in enumerate(veh):
            for oid in v["pending"]:
                pend_idx[oid] = (len(node_road), vi)
                node_road.append(orders[oid].customer_node)
                kind.append(("drop", oid))
        N = len(node_road)
        end = V

        # ---- travel matrix (seconds, int); pairs the model can never use stay FAR
        customers = {node_road[k] for k in range(V + 1, N) if kind[k][0] == "drop"}
        tt.link_all(customers, hour)
        for vi, v in enumerate(veh):
            tgt = {orders[oid].customer_node for oid in v["pending"]}
            if tgt:
                tt.link_from(v["node0"], tgt, hour, 1500.0)
        # Only arcs a plan can contain are priced (others stay FAR_S and are never used):
        #   start   -> pickups, and its own bag drops
        #   pickup  -> pickups, drops
        #   drop    -> pickups, drops
        # Pricing the rest (e.g. every rider's start -> every order's drop) cost thousands of exact A* queries per
        # solve, which dominated the run time, most of all while roads were closed.
        own_pending = [set() for _ in range(V)]
        for oid, (k, vi) in pend_idx.items():
            own_pending[vi].add(k)
        mat = [[FAR_S] * N for _ in range(N)]
        for a in range(N):
            ka = kind[a][0]
            if a == end:
                mat[a] = [0] * N
                continue
            for b in range(N):
                if a == b or b == end:
                    mat[a][b] = 0
                    continue
                kb = kind[b][0]
                if kb == "start" or (ka == "start" and kb == "drop" and b not in own_pending[a]):
                    continue                              # unused: stays FAR_S
                c = tt.cost(node_road[a], node_road[b], hour)
                mat[a][b] = INF_S if c == float("inf") else int(round(c))
        service = [0] * N
        for k in range(V + 1, N):
            if kind[k][0] == "drop":
                service[k] = int(orders[kind[k][1]].service_s)

        mgr = pywrapcp.RoutingIndexManager(N, V, list(range(V)), [end] * V)
        routing = pywrapcp.RoutingModel(mgr)
        arc = routing.RegisterTransitMatrix(mat)
        routing.SetArcCostEvaluatorOfAllVehicles(arc)
        time_mat = [[mat[a][b] + service[a] for b in range(N)] for a in range(N)]
        t_cb = routing.RegisterTransitMatrix(time_mat)
        routing.AddDimension(t_cb, HORIZON_S, HORIZON_S, False, "Time")
        tdim = routing.GetDimensionOrDie("Time")
        dem = [0] * N
        for k in range(V + 1, N):
            dem[k] = 1 if kind[k][0] == "pickup" else -1
        d_cb = routing.RegisterUnaryTransitVector(dem)
        routing.AddDimensionWithVehicleCapacity(d_cb, 0, [v["r"].capacity for v in veh], False, "Load")
        ldim = routing.GetDimensionOrDie("Load")

        solver = routing.solver()
        for vi, v in enumerate(veh):
            s_idx = routing.Start(vi)
            tdim.CumulVar(s_idx).SetRange(max(0, int(round(v["t0"] - t_now))), HORIZON_S)
            ldim.CumulVar(s_idx).SetRange(v["load0"], v["load0"])
        for oid in free:
            o = orders[oid]
            p, d = mgr.NodeToIndex(pu_idx[oid]), mgr.NodeToIndex(dr_idx[oid])
            routing.AddPickupAndDelivery(p, d)
            solver.Add(routing.VehicleVar(p) == routing.VehicleVar(d))
            solver.Add(tdim.CumulVar(p) <= tdim.CumulVar(d))
            tdim.CumulVar(p).SetMin(max(0, int(round(o.ready_at - t_now))))
            tdim.SetCumulVarSoftUpperBound(d, int(o.deadline - o.service_s - t_now), int(self.lam))
            routing.AddDisjunction([p, d], BIG_PENALTY, 2)
        for oid, (k, vi) in pend_idx.items():
            o = orders[oid]
            idx = mgr.NodeToIndex(k)
            routing.VehicleVar(idx).SetValues([-1, vi])   # a bag drop is served by the bag's rider (or, if no road
            routing.AddDisjunction([idx], BIG_PENALTY)    # leads there, left out; such a plan is never emitted)
            tdim.SetCumulVarSoftUpperBound(idx, int(o.deadline - o.service_s - t_now), int(self.lam))

        params = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
        params.local_search_metaheuristic = getattr(routing_enums_pb2.LocalSearchMetaheuristic, self.metaheuristic)
        if self.improvement_solutions:
            # stop once the objective has stopped improving over this many solutions (deterministic budget)
            params.improvement_limit_parameters.improvement_rate_coefficient = 0.25
            params.improvement_limit_parameters.improvement_rate_solutions_distance = self.improvement_solutions
        params.time_limit.FromMilliseconds(int(self.time_limit_s * 1000))
        if self.solution_limit:
            params.solution_limit = self.solution_limit

        # ---- warm start from the current plans (orders not in any plan start unassigned)
        routes = []
        for v in veh:
            route = []
            for s in v["old"][len(v["prefix"]):]:
                if s.kind == "pickup":
                    route.append(pu_idx[s.order_id])
                elif s.order_id in dr_idx:
                    route.append(dr_idx[s.order_id])
                else:
                    route.append(pend_idx[s.order_id][0])
            routes.append([mgr.NodeToIndex(k) for k in route])
        t0 = time.perf_counter()
        routing.CloseModelWithParameters(params)
        init = routing.ReadAssignmentFromRoutes(routes, True)
        sol = routing.SolveFromAssignmentWithParameters(init, params) if init is not None \
            else routing.SolveWithParameters(params)
        solver_ms = (time.perf_counter() - t0) * 1000.0

        code = routing.status()
        status = _STATUS.get(code, f"code_{code}")
        if sol is None:
            cls = "no_solution"
        elif code == 7:
            cls = "optimal"
        elif code == 2 or solver_ms >= self.time_limit_s * 1000.0 * 0.95:
            cls = "time_limited"
        else:
            cls = "feasible"
        ms = (time.perf_counter() - t_begin) * 1000.0       # whole decision: build matrix + model + solve
        self.solves.append({"t": t_now, "ms": ms, "solver_ms": solver_ms, "status": status, "class": cls, "orders": len(free),
                            "vehicles": V, "nodes": N})
        if sol is None:
            return []

        # ---- read the solution back into plans
        new_plan: dict[int, list[Stop]] = {}
        eta: dict[int, float] = {}
        served: set[int] = set()
        served_drops: set[int] = set()
        for vi, v in enumerate(veh):
            plan = list(v["prefix"])
            idx = routing.Start(vi)
            idx = sol.Value(routing.NextVar(idx))
            while not routing.IsEnd(idx):
                k = mgr.IndexToNode(idx)
                typ, oid = kind[k]
                o = orders[oid]
                if typ == "pickup":
                    plan.append(Stop("pickup", oid, node_road[k]))
                    served.add(oid)
                else:
                    plan.append(Stop("drop", oid, node_road[k]))
                    served_drops.add(oid)
                    eta[oid] = t_now + sol.Value(tdim.CumulVar(idx)) + o.service_s
                idx = sol.Value(routing.NextVar(idx))
            new_plan[vi] = plan

        out: list[Assignment] = []
        for vi, v in enumerate(veh):
            plan, old = new_plan[vi], v["old"]
            mine = [s.order_id for s in plan if s.kind == "pickup" and s not in v["prefix"]]
            if not mine or plan == old:
                continue
            # never emit a plan that loses an order this rider already holds and the solver dropped
            lost = {s.order_id for s in old[len(v["prefix"]):] if s.kind == "pickup"} - served
            if lost or not set(v["pending"]) <= served_drops:
                continue
            # one assignment per order that is new to this rider (for the event log); else one for the plan
            old_set = {s.order_id for s in old if s.kind == "pickup"}
            moved = [oid for oid in mine if oid not in old_set] or mine[:1]
            for oid in moved:
                e = eta.get(oid)
                out.append(Assignment(oid, v["r"].id, plan, at_risk=e is not None and e > orders[oid].deadline,
                                      eta=e, note=f"ortools {cls}"))
        return out

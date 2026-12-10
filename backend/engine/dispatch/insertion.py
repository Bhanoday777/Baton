"""Insertion dispatcher: cheapest feasible insertion of a new order into any rider's remaining plan.

For a new order (pickup at its store S, drop at its customer C) and every online rider with spare
capacity, try every position pair (i, j), i <= j, i.e. the pickup goes before original stop i and
the drop before original stop j. Pickup-before-drop holds by construction. For each candidate we
replay the rider's whole plan on the clock and get

    added_travel = travel(plan with order) - travel(plan without)          (seconds of riding)
    added_late   = sum of lateness over *all* orders on the route, after minus before
    cost         = added_travel + LAMBDA * added_late

A candidate is *feasible* when added_late == 0: the new order makes its 10-minute promise AND no
order already on the route is pushed past its own. Capacity is checked at every point of the replay
(the bag never exceeds `capacity`). Choice, in this order:

  1. the feasible candidate with the lowest cost (= lowest added travel, since added_late is 0),
  2. if none is feasible: the candidate with the lowest cost, which is the least-late option
     (lateness weighs LAMBDA times a second of riding), and the order is flagged `at_risk`,
  3. if there is no valid candidate at all (every rider full/offline): None -> the order is queued.

Ties break on (rider id, i, j), so decisions are deterministic.

Complexity per decision: R riders x O(k^2) position pairs x O(k) replay = O(R * k^3) with k stops
in a plan. Capacity bounds the bag, not the plan, but plans stay short (measured: see
docs/benchmarks.md), and every pair cost is an O(1) dict lookup after one bulk resolution around the
new customer (see travel.py), which is what makes the replay cheap. The textbook O(R * k^2) needs
slack-time bookkeeping, which only works for pure feasibility checks; we also need summed lateness.

Estimation assumptions (the simulator is the ground truth, these only drive decisions):
  * all travel times use the hour bucket of the decision, even if the plan crosses an hour line;
  * a moving rider is assumed to finish its current road segment before taking new instructions
    (exactly what the simulator does); a rider waiting at a store leaves at max(now, ready_at);
  * the trip home after the last stop is not costed.
"""
from __future__ import annotations

import math
import time

from ..metrics import percentile
from ..model import Assignment, Order, SimState, Stop
from .travel import TravelTimes

INF = math.inf
LAMBDA = 5.0          # one second of lateness costs as much as 5 s of extra riding; see docs/decisions.md
_EPS = 1e-6


class InsertionDispatcher:
    name = "insertion"
    tick_interval = None   # event-driven, like greedy: re-tried when a rider frees up

    def __init__(self, lam: float = LAMBDA, horizon_s: float = 900.0):
        self.lam = lam
        self.horizon_s = horizon_s
        self._tt: TravelTimes | None = None
        self._decisions = 0
        self._no_candidate = 0
        self._at_risk = 0
        self._cands = 0
        self._records: list[tuple[int, float]] = []     # (open orders at decision, ms)
        self.prepare_ms = 0.0

    # ------------------------------------------------------------------ interface
    def prepare(self, state: SimState) -> None:
        """Pre-compute store trees and the base legs of current plans for the new hour/closure set."""
        t0 = time.perf_counter()
        tt = self._oracle(state)
        hour = state.hour
        tt.warm_stores(hour)
        for r in state.riders:
            prev = r.next_free(state.t)[0]
            for s in r.plan:
                tt.cost(prev, s.node, hour)
                prev = s.node
        self.prepare_ms += (time.perf_counter() - t0) * 1000.0

    def on_order(self, order: Order, state: SimState) -> Assignment | None:
        t0 = time.perf_counter()
        a, n_open = self._decide(order, state, {})
        self._records.append((n_open, (time.perf_counter() - t0) * 1000.0))
        return a

    def on_tick(self, state: SimState) -> list[Assignment]:
        """Retry queued orders (FIFO). Plans built earlier in this call are reused via `overlay`."""
        out: list[Assignment] = []
        overlay: dict[int, list[Stop]] = {}
        for oid in list(state.queue):
            a, _ = self._decide(state.orders[oid], state, overlay)
            if a is not None:
                overlay[a.rider_id] = a.plan
                out.append(a)
        return out

    def stats(self) -> dict:
        buckets = {"<20": (0, 20), "20-59": (20, 60), "60-99": (60, 100), ">=100": (100, 10 ** 9)}
        by_open = {}
        for name, (lo, hi) in buckets.items():
            ms = [m for n, m in self._records if lo <= n < hi]
            by_open[name] = {"count": len(ms), "p50_ms": round(percentile(ms, 50), 3) if ms else None,
                             "p95_ms": round(percentile(ms, 95), 3) if ms else None}
        tt = self._tt
        return {
            "decisions": self._decisions,
            "queued_no_valid_insertion": self._no_candidate,
            "at_risk_assigned": self._at_risk,
            "mean_candidates_per_decision": round(self._cands / self._decisions, 1) if self._decisions else 0.0,
            "latency_by_open_orders": by_open,
            "prepare_ms_total": round(self.prepare_ms, 1),
            "store_trees_built": tt.builds if tt else 0,
            "bounded_searches": tt.searches if tt else 0,
            "astar_fallbacks": tt.fallbacks if tt else 0,
        }

    # ------------------------------------------------------------------ the algorithm
    def _oracle(self, state: SimState) -> TravelTimes:
        if self._tt is None:
            self._tt = TravelTimes(state.router, [s.node for s in state.stores], self.horizon_s)
        return self._tt

    def _decide(self, order: Order, state: SimState, overlay: dict) -> tuple[Assignment | None, int]:
        tt = self._oracle(state)
        hour = state.hour
        tt.sync(hour)
        S = state.stores[order.store_id].node
        C = order.customer_node
        riders = [r for r in state.riders if r.online]
        nodes: set[int] = set()
        n_open = len(state.queue)
        for r in riders:
            plan = overlay.get(r.id, r.plan)
            n_open += len(r.bag) + sum(1 for s in plan if s.kind == "pickup")
            nodes.update(s.node for s in plan)
        tt.link(C, nodes, hour)               # one pair of bounded searches covers every C<->stop pair

        best = None          # (key, rider, i, j, eta, feasible)
        for r in riders:
            plan = overlay.get(r.id, r.plan)
            found = self._best_for_rider(r, plan, order, S, C, state, tt, hour)
            if found is not None and (best is None or found[0] < best[0]):
                best = found
        self._decisions += 1
        if best is None:
            self._no_candidate += 1
            return None, n_open
        key, rider, plan_new, eta, feasible = best
        if not feasible:
            self._at_risk += 1
        return Assignment(order.id, rider.id, plan_new, at_risk=not feasible, eta=eta,
                          note=f"insertion cost={key[1]:.1f}s"), n_open

    def _first_leg(self, r, node0: int, t0: float, dst: int, tt: TravelTimes, hour: int) -> float:
        """Travel time from where the rider can next be re-planned to its first stop.

        A rider already riding toward `dst` has that leg computed by the simulator: reuse it.
        """
        leg = r.leg
        if leg is not None and leg.nodes[-1] == dst:
            return max(leg.end_t - t0, 0.0)
        return tt.cost(node0, dst, hour)

    def _best_for_rider(self, r, plan: list[Stop], order: Order, S: int, C: int, state: SimState,
                        tt: TravelTimes, hour: int):
        orders, cap = state.orders, r.capacity
        node0, t0 = r.next_free(state.t)
        locked = r.locked is not None and bool(plan) and plan[0] == r.locked
        m = len(plan)

        # ---- replay the base plan once: state after k stops, k = 0..m
        nodes, times, loads = [node0], [t0], [len(r.bag)]
        trav, late = [0.0], [0.0]
        for k, s in enumerate(plan):
            o = orders[s.order_id]
            if k == 0 and locked:                          # rider is already at this stop
                c, arrive = 0.0, t0
            else:
                c = self._first_leg(r, node0, t0, s.node, tt, hour) if k == 0 else tt.cost(nodes[-1], s.node, hour)
                if c == INF:
                    return None
                arrive = times[-1] + c
            if s.kind == "pickup":
                dep, load, lt = max(arrive, o.ready_at), loads[-1] + 1, 0.0
            else:
                dep = arrive + o.service_s
                if k == 0 and locked:                      # hand-over already under way
                    dep = max(t0, r.state_since + o.service_s)
                load, lt = loads[-1] - 1, max(0.0, dep - o.deadline)
            nodes.append(s.node), times.append(dep), loads.append(load)
            trav.append(trav[-1] + c), late.append(late[-1] + lt)

        lam, dl, svc, ready = self.lam, order.deadline, order.service_s, order.ready_at
        best = None
        cands = 0
        for i in range(1 if locked else 0, m + 1):          # pickup goes before original stop i
            if loads[i] + 1 > cap:
                continue
            c_ps = tt.cost(nodes[i], S, hour)
            if c_ps == INF:
                continue
            # run state: the plan up to the pickup, then original stops i..j-1 with the pickup aboard
            t_run, n_run = max(times[i] + c_ps, ready), S
            tr_run, la_run, ld_run = trav[i] + c_ps, late[i], loads[i] + 1
            for j in range(i, m + 1):                       # drop goes before original stop j
                c_d = tt.cost(n_run, C, hour)
                if c_d < INF:
                    t_d = t_run + c_d + svc
                    t2, n2, tr2, la2 = t_d, C, tr_run + c_d, la_run + max(0.0, t_d - dl)
                    ok = True
                    for k in range(j, m):                   # replay the tail after the drop
                        s = plan[k]
                        c = tt.cost(n2, s.node, hour)
                        if c == INF:
                            ok = False
                            break
                        o = orders[s.order_id]
                        arr = t2 + c
                        if s.kind == "pickup":
                            t2 = max(arr, o.ready_at)
                        else:
                            t2 = arr + o.service_s
                            la2 += max(0.0, t2 - o.deadline)
                        n2, tr2 = s.node, tr2 + c
                    if ok:
                        cands += 1
                        added_late = la2 - late[m]
                        feasible = added_late <= _EPS
                        cost = (tr2 - trav[m]) + lam * max(added_late, 0.0)
                        key = (not feasible, cost, r.id, i, j)
                        if best is None or key < best[0]:
                            best = (key, r, i, j, t_d, feasible)
                if j == m:
                    break
                s = plan[j]                                 # extend the run state by original stop j
                c = tt.cost(n_run, s.node, hour)
                if c == INF:
                    break
                o = orders[s.order_id]
                arr = t_run + c
                if s.kind == "pickup":
                    ld_run += 1
                    if ld_run > cap:
                        break
                    t_run = max(arr, o.ready_at)
                else:
                    ld_run -= 1
                    t_run = arr + o.service_s
                    la_run += max(0.0, t_run - o.deadline)
                n_run, tr_run = s.node, tr_run + c
        self._cands += cands
        if best is None:
            return None
        key, _, i, j, eta, feasible = best
        new = plan[:i] + [Stop("pickup", order.id, S)] + plan[i:j] + [Stop("drop", order.id, C)] + plan[j:]
        return key, r, new, eta, feasible

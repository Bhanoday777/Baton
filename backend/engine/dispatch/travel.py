"""Fast pairwise travel times for dispatchers (SIMULATED traffic, current hour bucket).

Why this exists: a single cold A* query costs ~10 ms on the full network, and one insertion
decision needs hundreds of pair costs. The pairs are not arbitrary though - every candidate
plan only contains

  * store nodes (3 of them) and customer nodes,
  * a pickup at the NEW order's store S and a drop at its NEW customer C.

So every new pair involves S or C, and we get them in bulk:

  S -> anything        one full forward tree from S         (per store, per hour)
  anything -> S        one full reverse tree into S         (per store, per hour)
  C <-> nearby stops   two *bounded* searches around C      (per order, radius = horizon)

All three are exact shortest travel times on the same weights the simulator rides on.
Only pairs farther apart than `horizon_s` are not resolved exactly: they are reported as
`inf`, and the dispatcher treats that insertion as unusable (a stop > 15 min of travel from
the new customer can never keep a 10-minute promise anyway). Anything else (e.g. the base legs
of a rider's current plan after an hour change) falls back to the exact cached A* in `Router`.

Everything is keyed by (hour bucket, closure version), so an hour change or a road closure
can never serve a stale cost.
"""
from __future__ import annotations

import math

from ..routing import INF, bounded_search


class TravelTimes:
    def __init__(self, router, store_nodes, horizon_s: float = 900.0):
        self.router = router
        self.G = router.G
        self.store_nodes = frozenset(store_nodes)
        self.horizon_s = horizon_s
        self._key: tuple | None = None
        self._fwd: dict[int, dict[int, float]] = {}
        self._rev: dict[int, dict[int, float]] = {}
        self._pair: dict[tuple[int, int], float] = {}
        self.builds = 0          # full store trees built
        self.searches = 0        # bounded searches run
        self.fallbacks = 0       # exact A* fallbacks

    # ------------------------------------------------------------------
    def sync(self, hour: int) -> None:
        """Drop everything if the hour bucket or the closed-edge set changed."""
        key = (hour, self.router.closure_version)
        if key != self._key:
            self._key = key
            self._fwd.clear()
            self._rev.clear()
            self._pair.clear()

    def _weights(self, hour: int) -> list[float]:
        return self.G.weights(hour, self.router.scale)

    def _tree(self, node: int, hour: int, reverse: bool) -> dict[int, float]:
        table = self._rev if reverse else self._fwd
        t = table.get(node)
        if t is None:
            self.builds += 1
            t = table[node] = bounded_search(self.G, node, self._weights(hour), self.router.closed,
                                             reverse=reverse)
        return t

    def warm_stores(self, hour: int) -> None:
        """Build the forward + reverse trees of every store for this hour (done outside timed decisions)."""
        self.sync(hour)
        for s in sorted(self.store_nodes):
            self._tree(s, hour, False)
            self._tree(s, hour, True)

    # ------------------------------------------------------------------
    def cost(self, u: int, v: int, hour: int) -> float:
        """Shortest travel time u -> v in seconds (inf = unreachable or beyond the horizon)."""
        if u == v:
            return 0.0
        c = self._pair.get((u, v))
        if c is not None:
            return c
        if v in self.store_nodes:
            c = self._tree(v, hour, True).get(u, INF)
        elif u in self.store_nodes:
            c = self._tree(u, hour, False).get(v, INF)
        else:
            self.fallbacks += 1
            c = self.router.route(u, v, hour)[0]
        self._pair[(u, v)] = c
        return c

    def link(self, c: int, others, hour: int) -> None:
        """Resolve c -> x and x -> c for every x in `others` with two bounded searches around c.

        Pairs with a store node are skipped (the store trees answer them). Results farther than
        the horizon are cached as inf.
        """
        pair = self._pair
        need_f = {x for x in others if x != c and x not in self.store_nodes and (c, x) not in pair}
        need_r = {x for x in others if x != c and x not in self.store_nodes and (x, c) not in pair}
        if c in self.store_nodes:
            return
        w, closed = self._weights(hour), self.router.closed
        if need_f:
            self.searches += 1
            d = bounded_search(self.G, c, w, closed, self.horizon_s, need_f)
            for x in need_f:
                pair[(c, x)] = d.get(x, INF)
        if need_r:
            self.searches += 1
            d = bounded_search(self.G, c, w, closed, self.horizon_s, need_r, reverse=True)
            for x in need_r:
                pair[(x, c)] = d.get(x, INF)

    def link_all(self, nodes, hour: int) -> None:
        """Resolve every pair among `nodes` (the OR-Tools matrix) with as few searches as possible.

        Between two solves only a few customers are new. Searching *from and into those* answers every
        pair that involves them. Looping over all customers instead made each old one run its own search
        just to reach the new ones: ~200 searches (seconds) per solve with 100 open orders.
        On a cold cache (new hour or closure) one forward search per node covers every ordered pair.
        """
        nodes = sorted(set(nodes) - self.store_nodes)           # store pairs come from the store trees
        pair = self._pair
        new = [c for c in nodes if sum((c, x) in pair for x in nodes) < len(nodes) / 2]
        if 2 * len(new) < len(nodes):                           # mostly warm: two searches per new node
            for c in new:
                self.link(c, nodes, hour)
        for c in nodes:                                         # cold start and any leftovers
            self.link_from(c, nodes, hour, self.horizon_s)

    def link_from(self, src: int, targets, hour: int, limit: float) -> None:
        """Resolve src -> x for x in targets (one forward search, radius `limit`); used for rider positions."""
        pair = self._pair
        need = {x for x in targets if x != src and x not in self.store_nodes and (src, x) not in pair}
        if not need:
            return
        self.searches += 1
        d = bounded_search(self.G, src, self._weights(hour), self.router.closed, limit, need)
        for x in need:
            pair[(src, x)] = d.get(x, INF)

    def lower_bound(self, u: int, v: int, hour: int) -> float:
        """Admissible straight-line lower bound (same heuristic as A*)."""
        lat, lon = self.G.coords_rad()
        a = (math.sin((lat[v] - lat[u]) / 2) ** 2
             + math.cos(lat[u]) * math.cos(lat[v]) * math.sin((lon[v] - lon[u]) / 2) ** 2)
        d = 2 * 6371008.8 * math.asin(math.sqrt(a))
        return d / self.G.max_speed_for(hour, self.router.scale)

"""My own Dijkstra and A* on travel-time weights, plus store trees and an LRU cache.

`weight` is a per-edge list of travel times (seconds), e.g. `G.weights(hour)`.
`closed` is an optional set of edge indices that must never be used.
"""
from __future__ import annotations

import heapq
import math
from collections import OrderedDict
from dataclasses import dataclass

from .graph import RoadGraph

INF = math.inf
_R = 6371008.8


@dataclass
class Stats:
    """Search effort counters, filled in when a Stats object is passed in."""
    expansions: int = 0   # nodes popped and settled
    relaxations: int = 0  # edges examined


def _reconstruct(parent: dict[int, int], src: int, dst: int) -> list[int]:
    path = [dst]
    while path[-1] != src:
        path.append(parent[path[-1]])
    path.reverse()
    return path


def dijkstra(G: RoadGraph, src: int, dst: int, weight: list[float],
             closed=None, stats: Stats | None = None) -> tuple[float, list[int]]:
    """Shortest travel time src->dst. Returns (cost, node path); (inf, []) if unreachable."""
    if src == dst:
        return 0.0, [src]
    indptr, adj = G.indptr, G.adj_to
    dist = {src: 0.0}
    parent: dict[int, int] = {}
    done: set[int] = set()
    pq = [(0.0, src)]
    exp = rel = 0
    while pq:
        d, u = heapq.heappop(pq)
        if u in done:  # stale entry (lazy deletion)
            continue
        done.add(u)
        exp += 1
        if u == dst:
            if stats:
                stats.expansions += exp
                stats.relaxations += rel
            return d, _reconstruct(parent, src, dst)
        for e in range(indptr[u], indptr[u + 1]):
            if closed and e in closed:
                continue
            rel += 1
            v = adj[e]
            nd = d + weight[e]
            if nd < dist.get(v, INF):
                dist[v] = nd
                parent[v] = u
                heapq.heappush(pq, (nd, v))
    if stats:
        stats.expansions += exp
        stats.relaxations += rel
    return INF, []


def astar(G: RoadGraph, src: int, dst: int, weight: list[float], closed=None,
          max_speed: float | None = None, stats: Stats | None = None) -> tuple[float, list[int]]:
    """A* with an admissible, consistent heuristic.

    h(v) = haversine(v, dst) / max_speed, where max_speed is the highest
    length/weight over all edges for this weighting. Any path from v to dst is at
    least the straight-line distance long and no edge is faster than max_speed,
    so h never overestimates (admissible). It also satisfies the triangle
    inequality h(u) <= h(v) + w(u,v) (consistent), so a node is final the first
    time it is popped and no re-opening is needed. Closing edges only raises true
    costs, so the heuristic stays admissible under closures.
    """
    if src == dst:
        return 0.0, [src]
    if max_speed is None:
        max_speed = G.max_speed_mps(weight)
    indptr, adj = G.indptr, G.adj_to
    lat, lon = G.coords_rad()
    lat_t, lon_t = lat[dst], lon[dst]
    cos_t = math.cos(lat_t)
    k = 2 * _R / max_speed

    def h(v: int) -> float:
        a = (math.sin((lat_t - lat[v]) / 2) ** 2
             + math.cos(lat[v]) * cos_t * math.sin((lon_t - lon[v]) / 2) ** 2)
        return k * math.asin(math.sqrt(a))

    g = {src: 0.0}
    parent: dict[int, int] = {}
    done: set[int] = set()
    pq = [(h(src), src)]
    exp = rel = 0
    while pq:
        _, u = heapq.heappop(pq)
        if u in done:
            continue
        done.add(u)
        exp += 1
        gu = g[u]
        if u == dst:
            if stats:
                stats.expansions += exp
                stats.relaxations += rel
            return gu, _reconstruct(parent, src, dst)
        for e in range(indptr[u], indptr[u + 1]):
            if closed and e in closed:
                continue
            rel += 1
            v = adj[e]
            ng = gu + weight[e]
            if ng < g.get(v, INF):
                g[v] = ng
                parent[v] = u
                heapq.heappush(pq, (ng + h(v), v))
    if stats:
        stats.expansions += exp
        stats.relaxations += rel
    return INF, []


@dataclass
class ShortestPathTree:
    """Single-source shortest-path tree: cost and parent to every reachable node."""
    src: int
    dist: dict[int, float]
    parent: dict[int, int]

    def cost(self, dst: int) -> float:
        return self.dist.get(dst, INF)

    def path(self, dst: int) -> list[int]:
        if dst not in self.dist:
            return []
        return _reconstruct(self.parent, self.src, dst)


def shortest_path_tree(G: RoadGraph, src: int, weight: list[float], closed=None) -> ShortestPathTree:
    """Dijkstra to every node (no early exit)."""
    indptr, adj = G.indptr, G.adj_to
    dist = {src: 0.0}
    parent: dict[int, int] = {}
    done: set[int] = set()
    pq = [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if u in done:
            continue
        done.add(u)
        for e in range(indptr[u], indptr[u + 1]):
            if closed and e in closed:
                continue
            v = adj[e]
            nd = d + weight[e]
            if nd < dist.get(v, INF):
                dist[v] = nd
                parent[v] = u
                heapq.heappush(pq, (nd, v))
    return ShortestPathTree(src, dist, parent)


def reverse_index(G: RoadGraph) -> tuple[list[int], list[int], list[int]]:
    """Reverse CSR: for node v, the edges *into* v are rindptr[v]:rindptr[v+1].

    Returns (rindptr, tail_of_edge, edge_id) so a search can walk the graph backwards
    while still reading `weight[edge_id]` and `closed` in the forward edge numbering.
    Built once per graph (O(m)) and cached on the graph object.
    """
    r = G._weights.get("reverse_index")
    if r is None:
        n, m = G.n_nodes, G.n_edges
        rindptr = [0] * (n + 1)
        for v in G.adj_to:
            rindptr[v + 1] += 1
        for i in range(n):
            rindptr[i + 1] += rindptr[i]
        pos = rindptr[:-1]
        tails, eids = [0] * m, [0] * m
        for u in range(n):
            for e in range(G.indptr[u], G.indptr[u + 1]):
                v = G.adj_to[e]
                p = pos[v]
                tails[p], eids[p] = u, e
                pos[v] = p + 1
        r = G._weights["reverse_index"] = (rindptr, tails, eids)
    return r


def bounded_search(G: RoadGraph, src: int, weight: list[float], closed=None, limit: float = INF,
                   targets=None, reverse: bool = False) -> dict[int, float]:
    """Dijkstra from `src` that stops early. Returns {node: cost} for every settled node.

    forward (default): cost src -> node.   reverse=True: cost node -> src (walks edges backwards).
    Stops when the next node costs more than `limit`, or - if `targets` is given - as soon as
    every target has been settled. Nodes not in the result are farther than `limit` (or unreachable);
    with targets given and not all found, the search ran to `limit`.
    """
    if reverse:
        ptr, nbr, eid = reverse_index(G)
    else:
        ptr, nbr, eid = G.indptr, G.adj_to, None
    best = {src: 0.0}
    settled: dict[int, float] = {}
    pq = [(0.0, src)]
    left = len(targets) if targets else 0
    while pq:
        d, u = heapq.heappop(pq)
        if u in settled:
            continue
        if d > limit:
            break
        settled[u] = d
        if targets and u in targets:
            left -= 1
            if left <= 0:
                break
        for k in range(ptr[u], ptr[u + 1]):
            e = k if eid is None else eid[k]
            if closed and e in closed:
                continue
            v = nbr[k]
            nd = d + weight[e]
            if nd < best.get(v, INF):
                best[v] = nd
                heapq.heappush(pq, (nd, v))
    return settled


class Router:
    """Routing front-end for the simulator: per-store trees + LRU node-to-node cache.

    Cache keys include the hour bucket and a closure-set version, so changing
    the hour or closing/reopening a road can never return a stale answer.
    """

    def __init__(self, G: RoadGraph, cache_size: int = 50_000, scale: float = 1.0):
        self.G = G
        self.scale = scale
        self.closed: frozenset[int] = frozenset()
        self.closure_version = 0
        self._cache: OrderedDict = OrderedDict()
        self._cache_size = cache_size
        self._trees: dict = {}
        self.hits = self.misses = 0

    def set_closed(self, closed) -> None:
        self.closed = frozenset(closed)
        self.closure_version += 1  # invalidates cache + trees via their keys

    def tree(self, store_node: int, hour: int) -> ShortestPathTree:
        key = (store_node, hour, self.closure_version)
        t = self._trees.get(key)
        if t is None:
            t = self._trees[key] = shortest_path_tree(
                self.G, store_node, self.G.weights(hour, self.scale), self.closed)
        return t

    def precompute_store_trees(self, store_nodes, hours) -> None:
        for s in store_nodes:
            for h in hours:
                self.tree(s, h)

    def route(self, u: int, v: int, hour: int) -> tuple[float, list[int]]:
        key = (u, v, hour, self.closure_version)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            self.hits += 1
            return hit
        self.misses += 1
        w = self.G.weights(hour, self.scale)
        res = astar(self.G, u, v, w, self.closed, self.G.max_speed_for(hour, self.scale))
        self._cache[key] = res
        if len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return res

    def geometry(self, path: list[int]) -> list[tuple[float, float]]:
        return self.G.path_geometry(path, self.closed)

import math
import random

import networkx as nx
import pytest

from engine.graph import RoadGraph
from engine.routing import INF, Router, Stats, astar, dijkstra, shortest_path_tree

from .helpers import random_grid, toy_graph

#   0 -4-> 1 -1-> 3 -3-> 4         hand-checked shortest 0->4 = 7 via 0,2,1,3,4
#   0 -1-> 2 -2-> 1 -7-> 4         (1->2 and 4->anything do not exist: one-way)
#   2 -5-> 3
TOY = {(0, 1): 4, (0, 2): 1, (2, 1): 2, (1, 3): 1, (2, 3): 5, (3, 4): 3, (1, 4): 7}

ALGOS = [dijkstra, astar]


@pytest.mark.parametrize("algo", ALGOS)
def test_toy_hand_checked(algo):
    G, w, _ = toy_graph(TOY)
    assert algo(G, 0, 4, w) == (7, [0, 2, 1, 3, 4])
    assert algo(G, 0, 3, w) == (4, [0, 2, 1, 3])
    assert algo(G, 2, 2, w) == (0.0, [2])


@pytest.mark.parametrize("algo", ALGOS)
def test_one_way_respected(algo):
    G, w, _ = toy_graph(TOY)
    assert algo(G, 2, 1, w)[0] == 2          # forward exists
    assert algo(G, 1, 2, w) == (INF, [])     # reverse does not: no path via a reverse edge


@pytest.mark.parametrize("algo", ALGOS)
def test_closed_edge_never_used(algo):
    G, w, idx = toy_graph(TOY)
    cost, path = algo(G, 0, 4, w, closed={idx[(2, 1)]})
    assert (cost, path) == (8, [0, 1, 3, 4])
    cost, path = algo(G, 0, 4, w, closed={idx[(2, 1)], idx[(1, 3)]})
    assert (cost, path) == (9, [0, 2, 3, 4])
    for c in (algo(G, 0, 4, w, closed={idx[(2, 1)]}),):
        assert (2, 1) not in list(zip(c[1], c[1][1:]))


@pytest.mark.parametrize("algo", ALGOS)
def test_unreachable(algo):
    G, w, idx = toy_graph(TOY)
    assert algo(G, 4, 0, w) == (INF, [])                       # sink node
    assert algo(G, 0, 4, w, closed={idx[(3, 4)], idx[(1, 4)]}) == (INF, [])  # all entries closed


def _path_cost(G, w, path):
    return sum(min(w[e] for e in range(G.indptr[a], G.indptr[a + 1]) if G.adj_to[e] == b)
               for a, b in zip(path, path[1:]))


def _check_vs_networkx(G, hour, n_pairs=200, seed=7):
    w = G.weights(hour)
    ms = G.max_speed_for(hour)
    oracle = G.to_networkx(w)
    rng = random.Random(seed)
    checked = 0
    while checked < n_pairs:
        s, t = rng.randrange(G.n_nodes), rng.randrange(G.n_nodes)
        try:
            want = nx.shortest_path_length(oracle, s, t, weight="weight")
        except nx.NetworkXNoPath:
            want = INF
        cd, pd = dijkstra(G, s, t, w)
        ca, pa = astar(G, s, t, w, max_speed=ms)
        assert cd == pytest.approx(want, rel=1e-9), (s, t)
        assert ca == pytest.approx(want, rel=1e-9), (s, t)
        if want < INF:
            # returned paths are real paths whose cost equals the reported cost
            assert _path_cost(G, w, pd) == pytest.approx(cd, rel=1e-9)
            assert _path_cost(G, w, pa) == pytest.approx(ca, rel=1e-9)
            assert pd[0] == pa[0] == s and pd[-1] == pa[-1] == t
        checked += 1


@pytest.mark.parametrize("hour", [None, 9, 18])
def test_200_random_pairs_synthetic_grid(hour):
    _check_vs_networkx(random_grid(), hour)


@pytest.mark.parametrize("hour", [None, 12, 18])
def test_200_random_pairs_real_network_vs_networkx(real_graph, hour):
    _check_vs_networkx(real_graph, hour)


def test_astar_never_expands_more_than_needed_on_grid():
    """A* (admissible h) must settle no more nodes than Dijkstra on average."""
    G = random_grid()
    w, ms = G.weights(18), G.max_speed_for(18)
    rng = random.Random(3)
    sd, sa = Stats(), Stats()
    for _ in range(50):
        s, t = rng.randrange(G.n_nodes), rng.randrange(G.n_nodes)
        dijkstra(G, s, t, w, stats=sd)
        astar(G, s, t, w, max_speed=ms, stats=sa)
    assert sa.expansions <= sd.expansions


def test_store_tree_matches_point_to_point():
    G = random_grid()
    w = G.weights(10)
    tree = shortest_path_tree(G, 5, w)
    rng = random.Random(1)
    for _ in range(40):
        t = rng.randrange(G.n_nodes)
        cost, _ = dijkstra(G, 5, t, w)
        assert tree.cost(t) == pytest.approx(cost)
        if cost < INF:
            assert _path_cost(G, w, tree.path(t)) == pytest.approx(cost)


def test_store_tree_respects_closures_and_unreachable():
    G, w, idx = toy_graph(TOY)
    tree = shortest_path_tree(G, 0, w, closed={idx[(3, 4)], idx[(1, 4)]})
    assert tree.cost(4) == INF and tree.path(4) == []
    assert tree.cost(3) == 4


def test_router_cache_hits_and_closure_invalidation():
    G = random_grid()
    r = Router(G)
    a = r.route(0, 100, 18)
    b = r.route(0, 100, 18)
    assert a == b and r.hits == 1 and r.misses == 1
    r.route(0, 100, 9)                       # different hour bucket -> separate entry
    assert r.misses == 2
    first_edge_closed = {G.best_edge(a[1][0], a[1][1])}
    r.set_closed(first_edge_closed)           # new closure version -> recompute
    c = r.route(0, 100, 18)
    assert r.misses == 3
    assert (a[1][0], a[1][1]) != (c[1][0], c[1][1]) or c[0] >= a[0]
    assert c[0] >= a[0]                       # closing an edge can only keep or raise cost


def test_router_lru_evicts():
    G = random_grid()
    r = Router(G, cache_size=2)
    r.route(0, 10, 9); r.route(0, 11, 9); r.route(0, 12, 9)
    assert len(r._cache) == 2


def test_geometry_follows_edge_shape_not_straight_line():
    mid = (77.6005, 12.9512)  # a bend that a straight line would not pass through
    geoms = {(0, 1): [(77.600, 12.95), mid, (77.601, 12.95)]}
    G, w, _ = toy_graph({(0, 1): 1, (1, 2): 1}, n=3, geoms=geoms)
    pts = G.path_geometry([0, 1, 2])
    assert mid in pts
    assert pts[0] == (77.600, 12.95) and pts[-1] == (G.lon[2], G.lat[2])
    assert len(pts) == len(set(pts))          # shared node not duplicated


def test_geometry_avoids_closed_parallel_edge():
    G = RoadGraph.from_edges([77.6, 77.601], [12.95, 12.95],
                             [(0, 1, 100, "other", [(77.6, 12.95), (77.6005, 12.951), (77.601, 12.95)]),
                              (0, 1, 120, "other", None)])
    assert (77.6005, 12.951) in G.path_geometry([0, 1])
    assert (77.6005, 12.951) not in G.path_geometry([0, 1], closed={0})

"""The travel-time oracle and bounded searches must agree exactly with plain Dijkstra."""
import random

from engine.dispatch.travel import TravelTimes
from engine.routing import INF, Router, bounded_search, dijkstra
from tests.helpers import random_grid

G = random_grid(rows=10, cols=10, seed=5)
W = G.weights(18)


def same(a, b):
    return a == b or abs(a - b) < 1e-9      # inf == inf for unreachable pairs


def test_bounded_search_forward_and_reverse_match_dijkstra():
    rng = random.Random(1)
    for _ in range(40):
        a, b = rng.randrange(G.n_nodes), rng.randrange(G.n_nodes)
        fwd = bounded_search(G, a, W, targets={b})
        rev = bounded_search(G, b, W, targets={a}, reverse=True)       # cost a -> b, found from b backwards
        want = dijkstra(G, a, b, W)[0]
        assert abs(fwd.get(b, INF) - want) < 1e-9
        assert abs(rev.get(a, INF) - want) < 1e-9


def test_bounded_search_limit_only_drops_far_nodes():
    full = bounded_search(G, 0, W)
    cut = bounded_search(G, 0, W, limit=120.0)
    assert cut and all(v <= 120.0 and full[k] == v for k, v in cut.items())
    assert all(v > 120.0 for k, v in full.items() if k not in cut)


def test_closed_edges_are_respected_by_bounded_search():
    closed = frozenset(range(0, G.n_edges, 3))
    d = bounded_search(G, 0, W, closed)
    for b in random.Random(2).sample(range(G.n_nodes), 15):
        assert same(d.get(b, INF), dijkstra(G, 0, b, W, closed)[0])


def test_oracle_equals_exact_routing_and_resyncs_on_closure():
    r = Router(G)
    stores = [3, 40, 77]
    tt = TravelTimes(r, stores, horizon_s=10_000)
    rng = random.Random(3)
    pairs = [(rng.randrange(G.n_nodes), rng.randrange(G.n_nodes)) for _ in range(40)]
    pairs += [(s, rng.randrange(G.n_nodes)) for s in stores] + [(rng.randrange(G.n_nodes), s) for s in stores]
    c = 17
    tt.sync(18)
    tt.link(c, {x for _, x in pairs} | {u for u, _ in pairs}, 18)
    for u, v in pairs:
        assert same(tt.cost(u, v, 18), dijkstra(G, u, v, G.weights(18))[0])
    for x in (5, 60, 90):
        assert same(tt.cost(c, x, 18), dijkstra(G, c, x, W)[0])
        assert same(tt.cost(x, c, 18), dijkstra(G, x, c, W)[0])
    # closing roads bumps the closure version: no stale answer may survive
    r.set_closed(frozenset(range(0, G.n_edges, 4)))
    tt.sync(18)
    for u, v in pairs[:15]:
        assert same(tt.cost(u, v, 18), dijkstra(G, u, v, G.weights(18), r.closed)[0])


def test_horizon_marks_far_pairs_unreachable_not_wrong():
    r = Router(G)
    tt = TravelTimes(r, [3], horizon_s=60.0)
    tt.sync(18)
    far = [x for x in range(G.n_nodes) if x != 3 and dijkstra(G, 50, x, W)[0] > 60]
    tt.link(50, set(far[:10]), 18)
    assert all(tt.cost(50, x, 18) == INF for x in far[:10])


# ---- link_all: every pair among a set of customers (what the OR-Tools matrix needs) -------------
def _linked(n, seed=4):
    tt = TravelTimes(Router(G), [3, 40, 77], horizon_s=10_000)
    tt.sync(18)
    nodes = random.Random(seed).sample([x for x in range(G.n_nodes) if x not in (3, 40, 77)], n)
    tt.link_all(nodes, 18)
    return tt, nodes


def assert_all_pairs_exact(tt, nodes):
    searches, fallbacks = tt.searches, tt.fallbacks
    for u in nodes:
        for v in nodes:
            assert same(tt.cost(u, v, 18), dijkstra(G, u, v, W)[0])
    assert (tt.searches, tt.fallbacks) == (searches, fallbacks)      # all answered from the cache


def test_link_all_cold_needs_at_most_one_search_per_node():
    tt, nodes = _linked(30)
    assert tt.searches <= 30
    assert_all_pairs_exact(tt, nodes)


def test_link_all_with_one_new_node_costs_two_searches_not_one_per_old_node():
    """The road_closure overrun: each old customer ran its own search just to reach the one new customer."""
    tt, nodes = _linked(30)
    new = next(x for x in range(G.n_nodes) if x not in nodes and x not in (3, 40, 77))
    before = tt.searches
    # the new node sorts anywhere among the old ones; the cost must not depend on where
    tt.link_all(nodes + [new], 18)
    assert tt.searches - before <= 2
    assert_all_pairs_exact(tt, nodes + [new])

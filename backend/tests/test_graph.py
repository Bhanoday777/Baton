import math

import pytest

from engine.graph import (BBOX, SPEEDS_KMH, OutsideBBox, RoadGraph, classify_highway,
                          haversine_m, traffic_multiplier)

from .helpers import random_grid


def test_classify_highway_incl_lists():
    assert classify_highway("primary") == "primary"
    assert classify_highway("secondary_link") == "secondary"
    assert classify_highway("residential") == "other"
    assert classify_highway(["residential", "tertiary"]) == "tertiary"  # best class wins


def test_traffic_multipliers_match_brief():
    assert traffic_multiplier(8, True) == traffic_multiplier(9, False) == 1.3
    assert traffic_multiplier(12, True) == 1.0
    assert traffic_multiplier(18, True) == 1.6 and traffic_multiplier(18, False) == 1.3
    assert traffic_multiplier(21, True) == 1.1
    assert traffic_multiplier(3, True) == 1.0


def test_weights_are_length_over_speed_times_multiplier():
    G = RoadGraph.from_edges([77.6, 77.601], [12.95, 12.95],
                             [(0, 1, 1000.0, "primary", None), (1, 0, 1000.0, "other", None)])
    free = G.weights(None)
    assert free[0] == pytest.approx(1000 / (SPEEDS_KMH["primary"] / 3.6))
    assert free[1] == pytest.approx(1000 / (SPEEDS_KMH["other"] / 3.6))
    assert G.weights(18)[0] == pytest.approx(free[0] * 1.6)
    assert G.weights(18)[1] == pytest.approx(free[1] * 1.3)
    assert G.weights(18, scale=1.4)[0] == pytest.approx(free[0] * 1.6 * 1.4)  # rain-style scaling


def test_max_speed_is_admissible_divisor():
    G = random_grid()
    w = G.weights(18)
    ms = G.max_speed_mps(w)
    for e in range(G.n_edges):
        assert G.length_m[e] / w[e] <= ms + 1e-12


def test_haversine_sanity():
    # one degree of latitude ~ 111.2 km
    assert haversine_m(12.0, 77.0, 13.0, 77.0) == pytest.approx(111_195, rel=1e-3)


def test_snap_nearest_and_rejects_outside():
    G = random_grid()
    i = 37
    assert G.snap(float(G.lat[i]) + 1e-6, float(G.lon[i]) + 1e-6) == i
    for lat, lon in [(13.5, 77.6), (12.95, 78.0), (12.8, 77.6), (12.95, 77.5)]:
        with pytest.raises(OutsideBBox):
            G.snap(lat, lon)
    assert BBOX["north"] > BBOX["south"]


def test_real_network_properties(real_graph):
    G = real_graph
    assert G.n_nodes > 1000 and G.n_edges > G.n_nodes
    # strongly connected: a tree from node 0 must reach every node
    from engine.routing import shortest_path_tree
    tree = shortest_path_tree(G, 0, G.weights(None))
    assert len(tree.dist) == G.n_nodes
    n = G.snap(12.9352, 77.6245)  # Koramangala sample store
    assert 0 <= n < G.n_nodes

"""Shared graph builders for tests."""
import random

from engine.graph import RoadGraph


def toy_graph(edges: dict, n: int = 5, geoms: dict | None = None):
    """Build a small RoadGraph from {(u, v): travel_time}. Nodes sit ~100 m apart on a line.

    Returns (G, weight list aligned with G's CSR edge order, {(u, v): edge index}).
    """
    lon = [77.60 + 0.001 * i for i in range(n)]
    lat = [12.95] * n
    es = [(u, v, None, "other", (geoms or {}).get((u, v))) for (u, v) in edges]
    G = RoadGraph.from_edges(lon, lat, es)
    idx, weight = {}, [0.0] * G.n_edges
    for u in range(n):
        for e in range(G.indptr[u], G.indptr[u + 1]):
            idx[(u, G.adj_to[e])] = e
            weight[e] = edges[(u, G.adj_to[e])]
    return G, weight, idx


def random_grid(rows=14, cols=14, seed=1, one_way_frac=0.15):
    """Synthetic city: jittered grid, mixed road classes, some one-way streets."""
    rng = random.Random(seed)
    lon, lat, edges = [], [], []
    for r in range(rows):
        for c in range(cols):
            lon.append(77.59 + 0.0065 * c + rng.uniform(-0.0008, 0.0008))
            lat.append(12.90 + 0.0065 * r + rng.uniform(-0.0008, 0.0008))
    cls = ["primary", "secondary", "tertiary", "other", "other"]
    for r in range(rows):
        for c in range(cols):
            u = r * cols + c
            for dr, dc in ((0, 1), (1, 0)):
                rr, cc = r + dr, c + dc
                if rr < rows and cc < cols:
                    v = rr * cols + cc
                    rc = rng.choice(cls)
                    if rng.random() < one_way_frac:
                        a, b = (u, v) if rng.random() < 0.5 else (v, u)
                        edges.append((a, b, None, rc, None))
                    else:
                        edges.append((u, v, None, rc, None))
                        edges.append((v, u, None, rc, None))
    return RoadGraph.from_edges(lon, lat, edges)


def make_scenario(**over):
    """A small Scenario for the synthetic grid (stores are the SAMPLE defaults, snapped to grid nodes)."""
    from engine.scenarios import Scenario
    d = {"name": "test", "start": "17:00", "end": "19:30", "fleet": {"riders": 6, "capacity": 3}}
    d.update(over)
    return Scenario.model_validate(d)

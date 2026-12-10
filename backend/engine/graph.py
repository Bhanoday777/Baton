"""Road network: download-once cache, speeds, hour-bucket weights, snapping.

Design notes (see docs/decisions.md):
* OSMnx / NetworkX are used only to download, persist (GraphML) and load the
  network. Everything the router touches lives in `RoadGraph`, a compact CSR
  (compressed sparse row) structure of plain Python lists, which is much faster
  to search in pure Python than a NetworkX MultiDiGraph.
* Traffic is SIMULATED: per-hour multipliers on free-flow travel time.
* Overpass is only ever queried by an explicit `python -m engine.graph --download`.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger("baton.graph")

# Bounding box (N, S, E, W): Koramangala, HSR, Indiranagar, BTM.
BBOX = {"north": 12.990, "south": 12.900, "east": 77.680, "west": 77.590}

# Two-wheeler free-flow speeds (km/h) by OSM highway class.
SPEEDS_KMH = {"primary": 22.0, "secondary": 20.0, "tertiary": 18.0, "other": 14.0}
_CLASS_OF_TAG = {
    "motorway": "primary", "motorway_link": "primary",
    "trunk": "primary", "trunk_link": "primary",
    "primary": "primary", "primary_link": "primary",
    "secondary": "secondary", "secondary_link": "secondary",
    "tertiary": "tertiary", "tertiary_link": "tertiary",
}
_CLASS_RANK = ["primary", "secondary", "tertiary", "other"]  # best first
MAJOR_CLASSES = {"primary", "secondary"}  # get the heavier peak congestion

# SIMULATED traffic multipliers on travel time, by hour of day.
# (start_hour, end_hour_exclusive, major_mult, other_mult)
_TRAFFIC_TABLE = [
    (8, 10, 1.3, 1.3),
    (10, 17, 1.0, 1.0),
    (17, 21, 1.6, 1.3),
    (21, 23, 1.1, 1.1),
]


def traffic_multiplier(hour: int, major: bool) -> float:
    """Simulated congestion multiplier for an hour bucket (0-23)."""
    for lo, hi, m_major, m_other in _TRAFFIC_TABLE:
        if lo <= hour < hi:
            return m_major if major else m_other
    return 1.0


def default_data_dir() -> Path:
    env = os.environ.get("BATON_DATA_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data"


GRAPHML_NAME = "bengaluru_drive.graphml"
META_NAME = "bengaluru_drive.meta.json"


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class OutsideBBox(ValueError):
    """Raised when a coordinate lies outside the supported bounding box."""


def classify_highway(tag) -> str:
    """Map an OSM `highway` tag (str or list of str) to a speed class."""
    tags = tag if isinstance(tag, (list, tuple)) else [tag]
    classes = [_CLASS_OF_TAG.get(str(t), "other") for t in tags]
    return min(classes, key=_CLASS_RANK.index)  # best (fastest) class wins


@dataclass
class RoadGraph:
    """Directed road graph in CSR form. Node ids are 0..n-1."""

    lon: np.ndarray                 # (n,)
    lat: np.ndarray                 # (n,)
    indptr: list[int]               # (n+1,) edges of node u are indptr[u]:indptr[u+1]
    adj_to: list[int]               # (m,) head node of each edge
    length_m: list[float]           # (m,)
    road_class: list[str]           # (m,)
    edge_geom: list[list[tuple[float, float]]]  # (m,) (lon, lat) polyline, tail->head
    osm_ids: list[int] = field(default_factory=list)  # node index -> OSM id
    _weights: dict = field(default_factory=dict, repr=False)

    # ---- construction -------------------------------------------------
    @classmethod
    def from_edges(cls, lon, lat, edges, osm_ids=None):
        """Build from an edge list [(u, v, length_m|None, class, geom|None)].

        Used by the toy-graph tests. Length defaults to the haversine distance.
        """
        n = len(lon)
        out = [[] for _ in range(n)]
        for u, v, length, rc, geom in edges:
            if length is None:
                length = haversine_m(lat[u], lon[u], lat[v], lon[v])
            if geom is None:
                geom = [(float(lon[u]), float(lat[u])), (float(lon[v]), float(lat[v]))]
            out[u].append((v, float(length), rc, geom))
        indptr, adj_to, length_m, rcs, geoms = [0], [], [], [], []
        for u in range(n):
            for v, length, rc, geom in out[u]:
                adj_to.append(v)
                length_m.append(length)
                rcs.append(rc)
                geoms.append(geom)
            indptr.append(len(adj_to))
        return cls(np.asarray(lon, float), np.asarray(lat, float), indptr, adj_to,
                   length_m, rcs, geoms, list(osm_ids) if osm_ids is not None else list(range(n)))

    @classmethod
    def from_networkx(cls, G) -> "RoadGraph":
        """Convert an OSMnx MultiDiGraph (lon=x, lat=y, length, highway, geometry)."""
        nodes = list(G.nodes)
        idx = {osm: i for i, osm in enumerate(nodes)}
        lon = [G.nodes[o]["x"] for o in nodes]
        lat = [G.nodes[o]["y"] for o in nodes]
        edges = []
        for u, v, d in G.edges(data=True):
            geom = d.get("geometry")
            pts = [(float(x), float(y)) for x, y in geom.coords] if geom is not None else None
            edges.append((idx[u], idx[v], float(d["length"]), classify_highway(d.get("highway")), pts))
        return cls.from_edges(lon, lat, edges, osm_ids=nodes)

    # ---- basic properties ---------------------------------------------
    def coords_rad(self) -> tuple[list[float], list[float]]:
        """(lat, lon) in radians as Python lists; cached for the A* heuristic."""
        c = self._weights.get("coords_rad")
        if c is None:
            c = self._weights["coords_rad"] = (np.radians(self.lat).tolist(), np.radians(self.lon).tolist())
        return c

    @property
    def n_nodes(self) -> int:
        return len(self.indptr) - 1

    @property
    def n_edges(self) -> int:
        return len(self.adj_to)

    def edge_tails(self) -> list[int]:
        tails = []
        for u in range(self.n_nodes):
            tails.extend([u] * (self.indptr[u + 1] - self.indptr[u]))
        return tails

    # ---- weights (travel time, seconds) --------------------------------
    def weights(self, hour: int | None = None, scale: float = 1.0) -> list[float]:
        """Per-edge travel time in seconds for an hour bucket.

        hour=None means free-flow (no simulated congestion). `scale` lets a
        scenario scale everything (e.g. rain x1.4). Cached per (hour, scale).
        """
        key = (hour, scale)
        w = self._weights.get(key)
        if w is None:
            w = []
            for length, rc in zip(self.length_m, self.road_class):
                t = length / (SPEEDS_KMH[rc] / 3.6)
                if hour is not None:
                    t *= traffic_multiplier(hour, rc in MAJOR_CLASSES)
                w.append(t * scale)
            self._weights[key] = w
        return w

    def max_speed_mps(self, weight: list[float]) -> float:
        """Highest effective speed (m/s) on any edge under this weighting.

        This is the divisor of the A* heuristic: no edge can be traversed faster
        than length/weight <= this, and length >= straight-line distance, so
        haversine / max_speed never overestimates the remaining time. O(m);
        callers that route many times pass `max_speed_for(hour)` instead.
        """
        return max(l / w for l, w in zip(self.length_m, weight) if w > 0)

    def max_speed_for(self, hour: int | None, scale: float = 1.0) -> float:
        """Cached max_speed_mps for the weights of (hour, scale)."""
        key = ("maxspeed", hour, scale)
        v = self._weights.get(key)
        if v is None:
            v = self._weights[key] = self.max_speed_mps(self.weights(hour, scale))
        return v

    # ---- snapping -------------------------------------------------------
    def snap(self, lat: float, lon: float) -> int:
        """Nearest node (equirectangular metric). Rejects points outside BBOX."""
        if not (BBOX["south"] <= lat <= BBOX["north"] and BBOX["west"] <= lon <= BBOX["east"]):
            raise OutsideBBox(f"({lat}, {lon}) is outside the supported bounding box")
        k = math.cos(math.radians(lat))
        d2 = (self.lat - lat) ** 2 + ((self.lon - lon) * k) ** 2
        return int(np.argmin(d2))

    # ---- geometry --------------------------------------------------------
    def path_geometry(self, path: list[int], closed=None) -> list[tuple[float, float]]:
        """Edge-level (lon, lat) polyline for a node path - real road shapes."""
        pts: list[tuple[float, float]] = []
        for a, b in zip(path, path[1:]):
            e = self.best_edge(a, b, closed=closed)
            seg = self.edge_geom[e]
            pts.extend(seg if not pts else seg[1:])
        if not pts and path:
            pts.append((float(self.lon[path[0]]), float(self.lat[path[0]])))
        return pts

    def best_edge(self, u: int, v: int, weight: list[float] | None = None, closed=None) -> int:
        """Index of the (cheapest, if weight given else shortest) edge u->v."""
        w = weight if weight is not None else self.length_m
        best, best_w = -1, math.inf
        for e in range(self.indptr[u], self.indptr[u + 1]):
            if closed and e in closed:
                continue
            if self.adj_to[e] == v and w[e] < best_w:
                best, best_w = e, w[e]
        if best < 0:
            raise KeyError(f"no edge {u}->{v}")
        return best

    def to_networkx(self, weight: list[float]):
        """MultiDiGraph with `weight` attr - used only as a test oracle."""
        import networkx as nx

        G = nx.MultiDiGraph()
        G.add_nodes_from(range(self.n_nodes))
        for u in range(self.n_nodes):
            for e in range(self.indptr[u], self.indptr[u + 1]):
                G.add_edge(u, self.adj_to[e], key=e, weight=weight[e])
        return G


# ---------------------------------------------------------------------------
# Download / cache / load
# ---------------------------------------------------------------------------
def graph_paths(data_dir: Path | None = None) -> tuple[Path, Path]:
    d = Path(data_dir) if data_dir else default_data_dir()
    return d / GRAPHML_NAME, d / META_NAME


def cache_status(data_dir: Path | None = None) -> dict:
    gp, mp = graph_paths(data_dir)
    status = {"cached": gp.exists(), "path": str(gp), "size_bytes": gp.stat().st_size if gp.exists() else None}
    if mp.exists():
        status["meta"] = json.loads(mp.read_text())
    return status


def download_graph(data_dir: Path | None = None, force: bool = False) -> Path:
    """Download the bbox once from Overpass, keep the largest SCC, save GraphML."""
    import osmnx as ox

    gp, mp = graph_paths(data_dir)
    if gp.exists() and not force:
        log.info("graph already cached at %s", gp)
        return gp
    gp.parent.mkdir(parents=True, exist_ok=True)
    log.info("downloading drive network for bbox %s", BBOX)
    G = ox.graph_from_bbox(
        bbox=(BBOX["west"], BBOX["south"], BBOX["east"], BBOX["north"]),
        network_type="drive", simplify=True, retain_all=True,
    )
    raw_n, raw_m = G.number_of_nodes(), G.number_of_edges()
    G = ox.truncate.largest_component(G, strongly=True)
    n, m = G.number_of_nodes(), G.number_of_edges()
    log.info("largest SCC kept: nodes %d/%d (dropped %d), edges %d/%d (dropped %d)",
             n, raw_n, raw_n - n, m, raw_m, raw_m - m)
    ox.save_graphml(G, gp)
    mp.write_text(json.dumps({
        "bbox": BBOX, "raw_nodes": raw_n, "raw_edges": raw_m,
        "nodes": n, "edges": m, "dropped_nodes": raw_n - n, "dropped_edges": raw_m - m,
        "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "OpenStreetMap contributors (ODbL) via OSMnx/Overpass",
    }, indent=2))
    return gp


def load_graph(data_dir: Path | None = None) -> RoadGraph:
    """Load the cached network from disk. Never touches the network."""
    import osmnx as ox

    gp, _ = graph_paths(data_dir)
    if not gp.exists():
        raise FileNotFoundError(
            f"{gp} not found. Run `python -m engine.graph --download` once to cache it.")
    return RoadGraph.from_networkx(ox.load_graphml(gp))


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.download:
        download_graph(force=a.force)
    t0 = time.perf_counter()
    g = load_graph()
    print(f"loaded {g.n_nodes} nodes, {g.n_edges} edges in {time.perf_counter() - t0:.2f}s")

import json

from fastapi import APIRouter, HTTPException, Response

from app import runner
from app.schemas.network import BBoxModel, NetworkInfo, Roads
from engine import graph

router = APIRouter()


@router.get("/network/info", response_model=NetworkInfo)
def network_info() -> NetworkInfo:
    """Bbox, node/edge counts and cache status. Reads the small sidecar JSON; never downloads."""
    st = graph.cache_status()
    meta = st.get("meta", {})
    return NetworkInfo(
        bbox=BBoxModel(**graph.BBOX),
        cached=st["cached"],
        cache_path=st["path"],
        cache_size_bytes=st["size_bytes"],
        nodes=meta.get("nodes"), edges=meta.get("edges"),
        raw_nodes=meta.get("raw_nodes"), raw_edges=meta.get("raw_edges"),
        dropped_nodes=meta.get("dropped_nodes"), dropped_edges=meta.get("dropped_edges"),
        downloaded_at=meta.get("downloaded_at"), source=meta.get("source"),
        hint=None if st["cached"] else "Run `python -m engine.graph --download` once to cache the network.",
    )


def _roads_body(g: graph.RoadGraph) -> str:
    """Every street once (a two-way street is two directed edges with mirrored geometry)."""
    seen, roads = set(), []
    for geom, road_class in zip(g.edge_geom, g.road_class):
        path = tuple((round(lon, 5), round(lat, 5)) for lon, lat in geom)
        key = min(path, path[::-1])
        if key not in seen:
            seen.add(key)
            roads.append({"major": road_class in graph.MAJOR_CLASSES, "path": path})
    return json.dumps({
        "notice": "SIMULATED traffic: fixed multipliers on travel time by hour of day, not live data.",
        "major_multiplier": [graph.traffic_multiplier(h, True) for h in range(24)],
        "other_multiplier": [graph.traffic_multiplier(h, False) for h in range(24)],
        "roads": roads,
    }, separators=(",", ":"))


@router.get("/network/roads", response_model=Roads)
def network_roads() -> Response:
    """Road shapes plus the SIMULATED congestion multipliers, so the map can colour roads by hour."""
    if not runner.graph_available():
        raise HTTPException(503, "road network not cached; run `python -m engine.graph --download` once")
    g = runner.get_graph()
    body = g._weights.get("roads_json")          # per-graph cache: built once, ~1 s on the full city
    if body is None:
        body = g._weights["roads_json"] = _roads_body(g)
    return Response(body, media_type="application/json")

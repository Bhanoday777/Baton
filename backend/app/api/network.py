from fastapi import APIRouter

from app.schemas.network import BBoxModel, NetworkInfo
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

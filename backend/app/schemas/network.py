from pydantic import BaseModel


class BBoxModel(BaseModel):
    north: float
    south: float
    east: float
    west: float


class Road(BaseModel):
    major: bool
    path: list[tuple[float, float]]


class Roads(BaseModel):
    notice: str
    major_multiplier: list[float]
    other_multiplier: list[float]
    roads: list[Road]


class NetworkInfo(BaseModel):
    bbox: BBoxModel
    cached: bool
    cache_path: str
    cache_size_bytes: int | None = None
    nodes: int | None = None
    edges: int | None = None
    raw_nodes: int | None = None
    raw_edges: int | None = None
    dropped_nodes: int | None = None
    dropped_edges: int | None = None
    downloaded_at: str | None = None
    source: str | None = None
    traffic_model: str = "SIMULATED hour-bucket multipliers (not live traffic)"
    hint: str | None = None

"""Request and response shapes for scenarios, runs, compare and playback."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Strategy = Literal["greedy", "insertion", "ortools"]
Seed = Field(ge=0, lt=2 ** 63, description="Same scenario + seed = same orders")


class DisruptionInfo(BaseModel):
    type: str
    start: int
    end: int | None = None


class ScenarioInfo(BaseModel):
    name: str
    description: str
    start: int = Field(description="Sim seconds since midnight")
    end: int
    riders: int
    capacity: int
    speed_scale: float = Field(description="SIMULATED slowdown on every road for the whole run")
    disruptions: list[DisruptionInfo]


class ScenarioList(BaseModel):
    scenarios: list[ScenarioInfo]
    strategies: list[str]


class RunRequest(BaseModel):
    scenario: str
    strategy: Strategy
    seed: int = Seed


class RunCreated(BaseModel):
    run_id: int


class CompareRequest(BaseModel):
    scenario: str
    seed: int = Seed
    strategies: list[Strategy] = Field(min_length=2, max_length=3)

    @field_validator("strategies")
    @classmethod
    def distinct(cls, v):
        if len(set(v)) != len(v):
            raise ValueError("strategies must be different from each other")
        return v


class CompareCreated(BaseModel):
    run_ids: list[int] = Field(description="Same order as the requested strategies")


class RunStatus(BaseModel):
    id: int
    scenario: str
    strategy: str
    seed: int
    status: Literal["queued", "running", "done", "failed"]
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    wall_seconds: float | None = None
    summary: dict | None = Field(None, description="Deterministic metrics, present when status is done")
    latency: dict | None = Field(None, description="Wall-clock decision latency (varies between runs)")
    dispatcher: dict | None = Field(None, description="Strategy-specific stats, e.g. OR-Tools solver statuses")


class Window(BaseModel):
    start: float
    end: float


class PlaybackStore(BaseModel):
    id: int
    key: str
    name: str
    lon: float
    lat: float


class Trip(BaseModel):
    rider_id: int
    home_store_id: int
    path: list[tuple[float, float, float]] = Field(description="[lon, lat, t] along road geometry")


class PlaybackOrder(BaseModel):
    id: int
    store_id: int
    zone: str
    lon: float
    lat: float
    created_at: float
    deadline: float
    prep_s: float
    assigned_at: float | None
    picked_up_at: float | None
    delivered_at: float | None
    rider_id: int | None
    status: str
    at_risk: bool
    fail_reason: str | None


class Playback(BaseModel):
    run_id: int
    scenario: str
    strategy: str
    seed: int
    data_notice: str
    window: Window
    stores: list[PlaybackStore]
    trips: list[Trip]
    orders: list[PlaybackOrder]
    events: list[dict] = Field(description="{t, type, ...} in the order they happened")
    metrics: list[dict] = Field(description="One cumulative snapshot per simulated minute")

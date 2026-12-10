"""Scenario files: load + validate YAML into typed objects.

A scenario is everything about a run except the seed and the strategy: the time
window, fleet, demand shape, traffic scale and a list of timed disruptions.
All stores, demand and traffic here are SAMPLE / SIMULATED data.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Annotated, Literal, Union

import numpy as np
import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

from .graph import MAJOR_CLASSES, RoadGraph  # noqa: F401  (MAJOR_CLASSES re-exported for docs)
from .model import Store


class ScenarioError(ValueError):
    """A scenario file is missing, unreadable or invalid."""


def parse_clock(v) -> int:
    """'HH:MM' -> seconds since midnight (ints pass through)."""
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    if isinstance(v, str):
        try:
            hh, mm = v.split(":")
            h, m = int(hh), int(mm)
        except ValueError:
            raise ValueError(f"time {v!r} is not HH:MM") from None
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 3600 + m * 60
    raise ValueError(f"time {v!r} is not a valid HH:MM")


Clock = Annotated[int, BeforeValidator(parse_clock)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StoreSpec(_Strict):
    key: str
    name: str
    lat: float
    lon: float
    fleet_share: float = Field(gt=0)   # relative share of the default rider split


# SAMPLE stores (approximate coordinates, snapped to the network at load time).
DEFAULT_STORES = (
    StoreSpec(key="koramangala", name="Koramangala (SAMPLE)", lat=12.9352, lon=77.6245, fleet_share=0.5),
    StoreSpec(key="indiranagar", name="Indiranagar (SAMPLE)", lat=12.9719, lon=77.6412, fleet_share=0.25),
    StoreSpec(key="hsr", name="HSR (SAMPLE)", lat=12.9116, lon=77.6474, fleet_share=0.25),
)


class Fleet(_Strict):
    riders: int = Field(default=20, ge=1, le=200)
    capacity: int = Field(default=4, ge=1, le=10)
    per_store: dict[str, int] | None = None   # explicit split; default is by fleet_share


class Surge(_Strict):
    start: Clock
    end: Clock
    multiplier: float = Field(gt=0, le=10)


class Demand(_Strict):
    multiplier: float = Field(default=1.0, gt=0, le=10)
    surges: tuple[Surge, ...] = ()


class Traffic(_Strict):
    # SIMULATED. Scales every edge's travel time for the whole run (rain = 1.4).
    speed_scale: float = Field(default=1.0, ge=0.5, le=5)


class StoreOutage(_Strict):
    type: Literal["store_outage"]
    store: str
    start: Clock
    end: Clock


class RiderDropout(_Strict):
    type: Literal["rider_dropout"]
    start: Clock
    count: int = Field(ge=1)          # riders chosen with the run's seed; they finish their bag, then go offline


class RoadClosure(_Strict):
    type: Literal["road_closure"]
    start: Clock
    end: Clock | None = None          # None = closed for the rest of the run
    lat: float
    lon: float
    radius_m: float = Field(gt=0, le=3000)
    classes: tuple[str, ...] = ("primary", "secondary")   # only these road classes close
    label: str = ""


Disruption = Annotated[Union[StoreOutage, RiderDropout, RoadClosure], Field(discriminator="type")]


class Scenario(_Strict):
    name: str
    description: str = ""
    start: Clock = 8 * 3600
    end: Clock = 23 * 3600
    fleet: Fleet = Fleet()
    demand: Demand = Demand()
    traffic: Traffic = Traffic()
    disruptions: tuple[Disruption, ...] = ()
    stores: tuple[StoreSpec, ...] = DEFAULT_STORES

    @model_validator(mode="after")
    def _check(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        keys = [s.key for s in self.stores]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate store keys")
        if self.fleet.per_store is not None:
            unknown = set(self.fleet.per_store) - set(keys)
            if unknown:
                raise ValueError(f"fleet.per_store names unknown stores {sorted(unknown)}")
            if sum(self.fleet.per_store.values()) != self.fleet.riders:
                raise ValueError("fleet.per_store must sum to fleet.riders")
        for s in self.demand.surges:
            if s.end <= s.start:
                raise ValueError("surge end must be after start")
        for d in self.disruptions:
            if not (self.start <= d.start < self.end):
                raise ValueError(f"{d.type} starts outside the scenario window")
            if getattr(d, "end", None) is not None and d.end <= d.start:
                raise ValueError(f"{d.type} end must be after start")
            if d.type == "store_outage" and d.store not in keys:
                raise ValueError(f"store_outage names unknown store {d.store!r}")
            if d.type == "rider_dropout" and d.count >= self.fleet.riders:
                raise ValueError("rider_dropout must leave at least one rider online")
        return self

    @property
    def start_s(self) -> int:
        return self.start

    @property
    def end_s(self) -> int:
        return self.end

    def demand_factor(self, t: float) -> float:
        """Scenario demand multiplier at sim time t (global x surge windows)."""
        f = self.demand.multiplier
        for s in self.demand.surges:
            if s.start <= t < s.end:
                f *= s.multiplier
        return f

    def riders_per_store(self) -> dict[str, int]:
        """Rider count per store key: explicit, else largest-remainder by fleet_share."""
        if self.fleet.per_store is not None:
            return {s.key: self.fleet.per_store.get(s.key, 0) for s in self.stores}
        total = sum(s.fleet_share for s in self.stores)
        raw = {s.key: self.fleet.riders * s.fleet_share / total for s in self.stores}
        out = {k: int(v) for k, v in raw.items()}
        for k in sorted(raw, key=lambda k: (-(raw[k] - out[k]), k))[: self.fleet.riders - sum(out.values())]:
            out[k] += 1
        return out


# ---------------------------------------------------------------------------
def scenario_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "scenarios"


def list_scenarios(directory: Path | None = None) -> list[str]:
    return sorted(p.stem for p in (directory or scenario_dir()).glob("*.yaml"))


def load_scenario(name_or_path: str, directory: Path | None = None) -> Scenario:
    p = Path(name_or_path)
    if not (p.suffix in (".yaml", ".yml") and p.exists()):
        p = (directory or scenario_dir()) / f"{name_or_path}.yaml"
    if not p.exists():
        raise ScenarioError(f"scenario {name_or_path!r} not found; available: {list_scenarios(directory)}")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ScenarioError(f"{p.name}: top level must be a mapping")
        return Scenario.model_validate(data)
    except yaml.YAMLError as e:
        raise ScenarioError(f"{p.name}: invalid YAML: {e}") from e
    except ValidationError as e:
        raise ScenarioError(f"{p.name}: {e}") from e


# ---------------------------------------------------------------------------
# Resolving a scenario against a concrete road graph
# ---------------------------------------------------------------------------
def resolve_stores(scenario: Scenario, graph: RoadGraph) -> list[Store]:
    """Snap the scenario's stores onto the network (ids follow the YAML order)."""
    return [Store(i, s.key, s.name, s.lat, s.lon, graph.snap(s.lat, s.lon)) for i, s in enumerate(scenario.stores)]


def closed_edges(graph: RoadGraph, spec: RoadClosure) -> frozenset[int]:
    """Edge indices of the given classes whose midpoint lies within radius of the closure centre."""
    heads = np.asarray(graph.adj_to)
    tails = np.asarray(graph.edge_tails())
    mid_lat = (graph.lat[tails] + graph.lat[heads]) / 2
    mid_lon = (graph.lon[tails] + graph.lon[heads]) / 2
    k = math.cos(math.radians(spec.lat))
    dy = (mid_lat - spec.lat) * 111_320.0
    dx = (mid_lon - spec.lon) * 111_320.0 * k
    near = dx * dx + dy * dy <= spec.radius_m ** 2
    cls = np.fromiter((c in spec.classes for c in graph.road_class), dtype=bool, count=graph.n_edges)
    return frozenset(int(e) for e in np.nonzero(near & cls)[0])

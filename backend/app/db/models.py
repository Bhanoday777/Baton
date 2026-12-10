"""The tables of §6. Sim times are seconds since midnight (08:00 == 28800), as in the engine.

Change a model -> write a migration in migrations/versions (tests/test_db.py fails if they drift).
"""
from __future__ import annotations

from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer,
                        LargeBinary, String, Text, UniqueConstraint)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, deferred, mapped_column

RUN_STATUSES = ("queued", "running", "done", "failed")


class Base(DeclarativeBase):
    pass


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    """For Alembic: ignore tables we did not create (PostGIS ships spatial_ref_sys and friends)."""
    return not (type_ == "table" and reflected and compare_to is None)


def _point():
    # spatial_index=False: the GiST indexes are declared explicitly below so they have known names
    return Geometry("POINT", srid=4326, spatial_index=False)


class Store(Base):
    """A SAMPLE dark store, at the road node it was snapped to."""
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    lon: Mapped[float] = mapped_column(Float)
    lat: Mapped[float] = mapped_column(Float)
    geom = mapped_column(_point(), nullable=False)
    __table_args__ = (
        UniqueConstraint("key", "lon", "lat", name="uq_stores_key_location"),
        Index("ix_stores_geom", "geom", postgresql_using="gist"),
    )


class ScenarioRow(Base):
    """One *version* of a scenario file: editing the YAML creates a new row, old runs keep theirs."""
    __tablename__ = "scenarios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    config_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("name", "config_hash", name="uq_scenarios_name_hash"),)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenarios.id"))
    strategy: Mapped[str] = mapped_column(String(32))
    seed: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wall_seconds: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))       # deterministic
    latency: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))       # wall-clock
    dispatcher_stats: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    store_ids: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))         # index = the engine's store id
    # all rider trajectories as one gzipped JSON blob; deferred so status polls never load it
    trajectories_gz: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    __table_args__ = (CheckConstraint(f"status IN {RUN_STATUSES}", name="ck_runs_status"),)


class OrderRow(Base):
    __tablename__ = "orders"
    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"), primary_key=True)
    order_no: Mapped[int] = mapped_column(Integer, primary_key=True)      # the engine's order id
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    zone: Mapped[str] = mapped_column(String(64))
    customer_geom = mapped_column(_point(), nullable=False)
    created_at: Mapped[float] = mapped_column(Float)
    deadline: Mapped[float] = mapped_column(Float)
    prep_s: Mapped[float] = mapped_column(Float)
    assigned_at: Mapped[float | None] = mapped_column(Float)
    picked_up_at: Mapped[float | None] = mapped_column(Float)
    delivered_at: Mapped[float | None] = mapped_column(Float)
    rider_id: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    at_risk: Mapped[bool] = mapped_column(Boolean)
    fail_reason: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (Index("ix_orders_customer_geom", "customer_geom", postgresql_using="gist"),)


class EventRow(Base):
    __tablename__ = "events"
    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)           # order of emission (ties in t)
    t: Mapped[float] = mapped_column(Float)
    type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (Index("ix_events_run_t", "run_id", "t"),)


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"
    run_id: Mapped[int] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)           # the final snapshot may repeat a t
    t: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict] = mapped_column(JSONB)

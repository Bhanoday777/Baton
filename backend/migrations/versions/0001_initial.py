"""Initial schema: stores, scenarios, simulation_runs, orders, events, metric_snapshots.

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _point():
    return Geometry("POINT", srid=4326, spatial_index=False)


def _run_fk():
    return sa.ForeignKey("simulation_runs.id", ondelete="CASCADE")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "stores",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("lon", sa.Float, nullable=False),
        sa.Column("lat", sa.Float, nullable=False),
        sa.Column("geom", _point(), nullable=False),
        sa.UniqueConstraint("key", "lon", "lat", name="uq_stores_key_location"),
    )
    op.create_index("ix_stores_geom", "stores", ["geom"], postgresql_using="gist")

    op.create_table(
        "scenarios",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("config", postgresql.JSONB, nullable=False),
        sa.UniqueConstraint("name", "config_hash", name="uq_scenarios_name_hash"),
    )

    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("scenario_id", sa.Integer, sa.ForeignKey("scenarios.id"), nullable=False),
        sa.Column("strategy", sa.String(32), nullable=False),
        sa.Column("seed", sa.BigInteger, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("wall_seconds", sa.Float),
        sa.Column("summary", postgresql.JSONB),
        sa.Column("latency", postgresql.JSONB),
        sa.Column("dispatcher_stats", postgresql.JSONB),
        sa.Column("store_ids", postgresql.ARRAY(sa.Integer)),
        sa.Column("trajectories_gz", sa.LargeBinary),
        sa.CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="ck_runs_status"),
    )

    op.create_table(
        "orders",
        sa.Column("run_id", sa.Integer, _run_fk(), primary_key=True),
        sa.Column("order_no", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("zone", sa.String(64), nullable=False),
        sa.Column("customer_geom", _point(), nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("deadline", sa.Float, nullable=False),
        sa.Column("prep_s", sa.Float, nullable=False),
        sa.Column("assigned_at", sa.Float),
        sa.Column("picked_up_at", sa.Float),
        sa.Column("delivered_at", sa.Float),
        sa.Column("rider_id", sa.Integer),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("at_risk", sa.Boolean, nullable=False),
        sa.Column("fail_reason", sa.String(64)),
    )
    op.create_index("ix_orders_customer_geom", "orders", ["customer_geom"], postgresql_using="gist")

    op.create_table(
        "events",
        sa.Column("run_id", sa.Integer, _run_fk(), primary_key=True),
        sa.Column("seq", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("t", sa.Float, nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
    )
    op.create_index("ix_events_run_t", "events", ["run_id", "t"])

    op.create_table(
        "metric_snapshots",
        sa.Column("run_id", sa.Integer, _run_fk(), primary_key=True),
        sa.Column("seq", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("t", sa.Float, nullable=False),
        sa.Column("metrics", postgresql.JSONB, nullable=False),
    )


def downgrade() -> None:
    for table in ("metric_snapshots", "events", "orders", "simulation_runs", "scenarios", "stores"):
        op.drop_table(table)

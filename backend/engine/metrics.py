"""Metrics, all computed from what the simulator did (nothing hard-coded).

Two kinds of output, kept apart on purpose:
* `summarize()`  - deterministic: same scenario + seed + strategy -> identical dict.
* `latency_stats()` - wall-clock decision latency; varies run to run, so it is NOT part of the summary.
"""
from __future__ import annotations

import numpy as np

from .model import BUSY_STATES, Order, Rider


def _r(x: float, nd: int = 3) -> float:
    return round(float(x), nd)


def percentile(values: list[float], q: float) -> float:
    return float(np.percentile(values, q)) if values else 0.0


class LiveCounters:
    """Incremental totals so a per-minute snapshot is O(riders), not O(orders)."""

    def __init__(self) -> None:
        self.created = self.delivered = self.on_time = self.failed = 0
        self.sum_delivery_s = 0.0

    def order_created(self) -> None:
        self.created += 1

    def order_delivered(self, o: Order) -> None:
        self.delivered += 1
        self.sum_delivery_s += o.delivered_at - o.created_at
        if o.delivered_at <= o.deadline:
            self.on_time += 1

    def order_failed(self) -> None:
        self.failed += 1


def snapshot(t: float, c: LiveCounters, riders: list[Rider], queued: int, open_orders: int,
             at_risk_open: int, km: float) -> dict:
    """One per-minute metrics row (cumulative since the start of the run)."""
    resolved = c.delivered + c.failed
    return {
        "t": _r(t, 1),
        "created": c.created,
        "delivered": c.delivered,
        "failed": c.failed,
        "on_time": c.on_time,
        # share of orders resolved so far that met the promise (failed orders count as not on time)
        "on_time_pct": _r(100.0 * c.on_time / resolved, 2) if resolved else None,
        "avg_delivery_min": _r(c.sum_delivery_s / 60.0 / c.delivered, 2) if c.delivered else None,
        "active_riders": sum(1 for r in riders if r.state in BUSY_STATES),
        "idle_riders": sum(1 for r in riders if r.state == "idle"),
        "offline_riders": sum(1 for r in riders if r.state == "offline"),
        "queued": queued,
        "open_orders": open_orders,
        "at_risk": at_risk_open,
        "km": _r(km, 2),
    }


def summarize(*, scenario: str, strategy: str, seed: int, orders: list[Order], riders: list[Rider],
              snapshots: list[dict], start_t: float, end_t: float) -> dict:
    """Final deterministic summary of a run."""
    delivered = [o for o in orders if o.status == "delivered"]
    failed = [o for o in orders if o.status == "failed"]
    on_time = [o for o in delivered if o.delivered_at <= o.deadline]
    minutes = [(o.delivered_at - o.created_at) / 60.0 for o in delivered]
    n = len(orders)

    online_s = sum((r.offline_at if r.offline_at is not None else end_t) - start_t for r in riders)
    busy_s = sum(sum(r.state_time.get(s, 0.0) for s in BUSY_STATES) for r in riders)
    q = [s["queued"] for s in snapshots] or [0]
    reasons: dict[str, int] = {}
    for o in failed:
        reasons[o.fail_reason or "unknown"] = reasons.get(o.fail_reason or "unknown", 0) + 1

    return {
        "scenario": scenario,
        "strategy": strategy,
        "seed": seed,
        "orders": {
            "total": n,
            "delivered": len(delivered),
            "failed": len(failed),
            "on_time": len(on_time),
            "late": len(delivered) - len(on_time),
            "at_risk_flagged": sum(1 for o in orders if o.at_risk),
            # late by geometry: no strategy can meet the promise (rider already at the store)
            "infeasible_best_case": sum(1 for o in orders if o.infeasible),
            "failed_reasons": dict(sorted(reasons.items())),
        },
        # failed orders count as not on time, so this is on_time / total orders
        "on_time_pct": _r(100.0 * len(on_time) / n, 2) if n else None,
        "delivery_minutes": {
            "avg": _r(np.mean(minutes), 2) if minutes else None,
            "p50": _r(percentile(minutes, 50), 2) if minutes else None,
            "p90": _r(percentile(minutes, 90), 2) if minutes else None,
        },
        "total_km": _r(sum(r.km_done_m for r in riders) / 1000.0, 2),
        "rider_utilization": _r(busy_s / online_s, 4) if online_s else 0.0,
        "orders_per_rider_hour": _r(len(delivered) / (online_s / 3600.0), 3) if online_s else 0.0,
        "queue": {"max": max(q), "avg": _r(float(np.mean(q)), 2)},
        "sim_window": {"start": start_t, "last_event": _r(end_t, 1)},
    }


def latency_stats(ms: list[float]) -> dict:
    """Wall-clock dispatch decision latency (milliseconds)."""
    if not ms:
        return {"count": 0, "p50_ms": None, "p95_ms": None, "max_ms": None, "mean_ms": None}
    return {"count": len(ms), "p50_ms": _r(percentile(ms, 50), 3), "p95_ms": _r(percentile(ms, 95), 3),
            "max_ms": _r(max(ms), 3), "mean_ms": _r(float(np.mean(ms)), 3)}

"""The only things the model can do: three read-only, validated queries over one run's events and metrics.

The model never writes SQL and never chooses the run: `run_id` comes from the URL, and any argument
not listed here is rejected. Every row returned carries an id, which the answer has to cite:
  M<seq>  a per-minute row of metric_snapshots
  E<seq>  a row of events
  C<n>    a count over the events table (numbered within one question)
"""
from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.db import repository
from engine.scenarios import parse_clock

EventType = Literal[
    "ORDER_CREATED", "ORDER_ASSIGNED", "ORDER_QUEUED", "ORDER_AT_RISK", "ORDER_DELIVERED", "ORDER_FAILED",
    "ORDER_REHOMED", "ORDER_REQUEUED", "ORDER_PICKED_UP", "RIDER_DROPOUT", "RIDER_OFFLINE", "DISRUPTION",
    "HOUR_CHANGE",
]
# listed when no type is given: the rare events that usually explain a change
NOTABLE = ["DISRUPTION", "HOUR_CHANGE", "RIDER_DROPOUT", "ORDER_REHOMED", "ORDER_FAILED"]
MAX_METRIC_ROWS = 40
MAX_EVENT_ROWS = 40


class ToolError(ValueError):
    """The model asked for something that is not allowed. The message is sent back to it."""


class Ids:
    """Numbers the count rows, so ids stay unique across several tool calls in one question."""

    def __init__(self) -> None:
        self.n = 0

    def next_count(self) -> str:
        self.n += 1
        return f"C{self.n}"


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str = Field(pattern=r"^\d{1,2}:\d{2}$")
    end: str = Field(pattern=r"^\d{1,2}:\d{2}$")

    @model_validator(mode="after")
    def _order(self):
        if parse_clock(self.end) < parse_clock(self.start):
            raise ValueError("end must not be before start")
        return self

    @property
    def seconds(self) -> tuple[float, float]:
        return float(parse_clock(self.start)), float(parse_clock(self.end))


class MetricsArgs(Window):
    every_minutes: int = Field(10, ge=1, le=120)


class EventsArgs(Window):
    type: EventType | None = None
    limit: int = Field(20, ge=1, le=MAX_EVENT_ROWS)


def _clock(t: float, seconds: bool = False) -> str:
    s = int(t)
    out = f"{s // 3600 % 24:02d}:{s // 60 % 60:02d}"
    return f"{out}:{s % 60:02d}" if seconds else out


def get_metrics(run_id: int, a: MetricsArgs, ids: Ids) -> list[dict]:
    t0, t1 = a.seconds
    every = a.every_minutes
    while (t1 - t0) / (every * 60) >= MAX_METRIC_ROWS:
        every *= 2
    rows, previous = [], None
    for seq, t, m in repository.metric_rows(run_id, t0, t1):
        if round(t - t0) % (every * 60):
            continue
        row = {"id": f"M{seq}", "time": _clock(t), "t": t,
               "on_time_pct_since_start": m["on_time_pct"], "avg_delivery_min_since_start": m["avg_delivery_min"],
               "active_riders": m["active_riders"], "offline_riders": m["offline_riders"],
               "queued": m["queued"], "open_orders": m["open_orders"], "at_risk": m["at_risk"]}
        if previous is not None:
            # the cumulative percentage hides a sudden drop, so also give what happened since the previous row
            done = (m["delivered"] + m["failed"]) - (previous["delivered"] + previous["failed"])
            row["new_orders_this_interval"] = m["created"] - previous["created"]
            row["finished_this_interval"] = done
            row["on_time_pct_this_interval"] = (
                round(100 * (m["on_time"] - previous["on_time"]) / done, 1) if done else None)
        previous = m
        rows.append(row)
    return rows


def count_events(run_id: int, a: Window, ids: Ids) -> list[dict]:
    t0, t1 = a.seconds
    return [{"id": ids.next_count(), "time": _clock(t0), "t": t0, "until": _clock(t1), "type": typ, "count": n}
            for typ, n in repository.event_counts(run_id, t0, t1)]


def get_events(run_id: int, a: EventsArgs, ids: Ids) -> list[dict]:
    t0, t1 = a.seconds
    types = [a.type] if a.type else NOTABLE
    return [{**payload, "id": f"E{seq}", "time": _clock(t, seconds=True), "t": t, "type": typ}
            for seq, t, typ, payload in repository.event_rows(run_id, t0, t1, types, a.limit)]


_TOOLS = {"get_metrics": (MetricsArgs, get_metrics), "count_events": (Window, count_events),
          "get_events": (EventsArgs, get_events)}


def run_tool(run_id: int, name: str, args: dict, ids: Ids) -> list[dict]:
    if name not in _TOOLS:
        raise ToolError(f"unknown tool {name!r}; available: {sorted(_TOOLS)}")
    model, fn = _TOOLS[name]
    try:
        parsed = model.model_validate(args)
    except (ValidationError, ValueError) as e:
        errors = e.errors() if isinstance(e, ValidationError) else [{"loc": (), "msg": str(e)}]
        raise ToolError("; ".join(f"{'.'.join(map(str, x['loc'])) or 'args'}: {x['msg']}" for x in errors)) from None
    return fn(run_id, parsed, ids)


# ----------------------------------------------------------------------------- what the model is told
_TIME = {"type": "string", "description": "simulated clock time, 24h HH:MM"}


def _spec(name: str, description: str, extra: dict | None = None) -> dict:
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": {"start": _TIME, "end": _TIME, **(extra or {})},
                           "required": ["start", "end"]}}


SPECS = [
    _spec("get_metrics", "Metrics over time: on-time %, queue, at-risk orders, active and offline riders. "
          "Start here to see when something changed.",
          {"every_minutes": {"type": "integer", "description": "spacing between rows, default 10"}}),
    _spec("count_events", "How many events of each type happened between two times."),
    _spec("get_events", "Individual events. Without `type`, returns disruptions, hour (traffic) changes, "
          "rider dropouts, re-homed and failed orders.",
          {"type": {"type": "string", "enum": list(get_args(EventType))},
           "limit": {"type": "integer", "description": f"max rows, up to {MAX_EVENT_ROWS}"}}),
]

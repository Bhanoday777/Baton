"""Runs simulations in the background, one at a time.

A single worker thread, not FastAPI's BackgroundTasks: those share the request thread pool, so several
runs would execute at once, compete for the GIL and inflate the decision latencies we report.
Queued runs simply wait their turn. No Celery/Redis (out of scope); the cost is that a restart loses
the queue, so unfinished runs are marked failed at startup.
"""
from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor, wait
from functools import lru_cache

from app.db import repository
from engine import graph as graph_mod
from engine.run import run_scenario

log = logging.getLogger("baton.runner")

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sim")
_pending: set[Future] = set()


def graph_available() -> bool:
    return graph_mod.cache_status()["cached"]


@lru_cache(maxsize=1)
def get_graph():
    """Loaded from disk on the first run, then reused (never downloads)."""
    return graph_mod.load_graph()


def submit(run_id: int) -> None:
    f = _executor.submit(execute, run_id)
    _pending.add(f)
    f.add_done_callback(_pending.discard)


def wait_idle(timeout: float = 120.0) -> None:
    """Block until every submitted run has finished (used by tests)."""
    wait(list(_pending), timeout=timeout)


def execute(run_id: int) -> None:
    try:
        scenario, strategy, seed = repository.start_run(run_id)
        graph = get_graph()
        repository.save_result(run_id, graph, run_scenario(graph, scenario, strategy, seed))
    except Exception as exc:  # the thread must survive, and the client must see why
        log.exception("run %s failed", run_id)
        try:
            repository.fail_run(run_id, f"{type(exc).__name__}: {exc}"[:2000])
        except Exception:
            log.exception("run %s: could not record the failure", run_id)

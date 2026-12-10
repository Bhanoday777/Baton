"""Database connection. Reads DATABASE_URL at call time so the API can start (and say so) without a database."""
from __future__ import annotations

import os
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


class DatabaseUnavailable(RuntimeError):
    pass


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise DatabaseUnavailable("DATABASE_URL is not set; runs need PostgreSQL + PostGIS")
    return url


@lru_cache(maxsize=4)
def _engine_for(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


def get_engine() -> Engine:
    return _engine_for(database_url())


@contextmanager
def session_scope():
    """One transaction: commits on success, rolls back on any exception."""
    with Session(get_engine()) as session, session.begin():
        yield session

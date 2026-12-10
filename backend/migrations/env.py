"""Alembic environment. Usage (from backend/, with DATABASE_URL set):  alembic upgrade head"""
from alembic import context

from app.db.models import Base, include_object
from app.db.session import get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_object=include_object)
    with context.begin_transaction():
        context.run_migrations()

import os

from fastapi import APIRouter

from app.schemas.health import DbStatus, HealthResponse

router = APIRouter()
VERSION = "0.1.0"


def check_db() -> DbStatus:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return DbStatus(status="unconfigured", detail="DATABASE_URL not set")
    try:
        import psycopg

        # SQLAlchemy-style URLs ("postgresql+psycopg://") -> plain libpq URL
        dsn = url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return DbStatus(status="ok")
    except Exception as exc:  # report honestly, never pretend
        return DbStatus(status="down", detail=type(exc).__name__ + ": " + str(exc).splitlines()[0][:160])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=VERSION, db=check_db())

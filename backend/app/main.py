import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api import benchmarks, copilot, health, network, runs, scenarios
from app.db import repository
from app.db.session import DatabaseUnavailable

log = logging.getLogger("baton.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        n = repository.fail_interrupted_runs()
        if n:
            log.warning("marked %d interrupted run(s) as failed", n)
    except Exception as exc:  # the API still starts; /api/health reports the database
        log.warning("database not ready at startup: %s", type(exc).__name__)
    yield


app = FastAPI(title="Baton API", version=health.VERSION, lifespan=lifespan,
              description="Dispatch and routing simulator. Traffic is SIMULATED; stores/orders are SAMPLE data.")

origins = os.environ.get("BATON_CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
# a full day of playback is ~2 MB of JSON and shrinks about 5x
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)


@app.exception_handler(DatabaseUnavailable)
def no_database(_: Request, exc: DatabaseUnavailable):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(OperationalError)
def database_down(_: Request, exc: OperationalError):
    log.warning("database error: %s", str(exc.orig).splitlines()[0])
    return JSONResponse({"detail": "database unreachable; see /api/health"}, status_code=503)


for module in (health, network, scenarios, runs, benchmarks, copilot):
    app.include_router(module.router, prefix="/api")

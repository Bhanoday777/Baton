import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app.schemas.benchmarks import Benchmarks

router = APIRouter()


def results_path() -> Path:
    env = os.environ.get("BATON_BENCHMARKS_PATH")
    return Path(env) if env else Path(__file__).resolve().parents[3] / "docs" / "benchmarks.json"


@router.get("/benchmarks", response_model=Benchmarks)
def benchmarks() -> Benchmarks:
    """The results last written by `bench.py`, unchanged. Nothing is computed or typed in here."""
    path = results_path()
    if not path.exists():
        raise HTTPException(404, "no benchmark results yet; run `python bench.py` in backend/")
    generated = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return Benchmarks(generated_at=generated, **json.loads(path.read_text(encoding="utf-8")))

from datetime import datetime

from pydantic import BaseModel


class Benchmarks(BaseModel):
    generated_at: datetime
    machine: dict
    workers: int
    seeds: list[int]
    runs: list[dict]
    serial_insertion: list[dict]

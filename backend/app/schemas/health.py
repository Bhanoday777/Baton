from pydantic import BaseModel


class DbStatus(BaseModel):
    status: str  # "ok" | "down" | "unconfigured"
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str  # "ok" if the API is up; db reported separately
    version: str
    db: DbStatus

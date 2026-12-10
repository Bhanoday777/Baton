from pydantic import BaseModel, Field


class CopilotStatus(BaseModel):
    enabled: bool
    provider: str | None = None
    model: str | None = None
    detail: str | None = None


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ToolUse(BaseModel):
    tool: str
    args: dict
    rows: int
    error: str | None = None


class Answer(BaseModel):
    answered: bool
    answer: str | None = Field(None, description="Present only if every citation matches a row a tool returned")
    citations: list[dict] = Field(description="The cited rows, each with id, time and t")
    tool_calls: list[ToolUse]
    message: str | None = None

from typing import Any

from pydantic import BaseModel, Field


class Step(BaseModel):
    id: int
    description: str
    depends_on: list[int] = Field(default_factory=list)


class Review(BaseModel):
    approved: bool
    feedback: str = ""


class PlanningRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    max_rounds: int = Field(default=2, ge=1, le=5)


class PlanningEvent(BaseModel):
    agent: str
    kind: str  # plan / result / review
    content: Any


class PlanningResponse(BaseModel):
    goal: str
    provider: str
    approved: bool
    rounds: int
    steps: list[Step]
    results: dict[int, str]
    review: Review
    events: list[PlanningEvent]

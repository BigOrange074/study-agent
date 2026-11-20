"""Shared blackboard: agents exchange intermediate results through it."""
from dataclasses import dataclass, field
from typing import Any

from app.schemas.planning import PlanningEvent


@dataclass
class Blackboard:
    goal: str
    results: dict[int, str] = field(default_factory=dict)
    events: list[PlanningEvent] = field(default_factory=list)

    def post(self, agent: str, kind: str, content: Any) -> None:
        self.events.append(PlanningEvent(agent=agent, kind=kind, content=content))

    def results_for(self, step_ids: list[int]) -> dict[int, str]:
        return {i: self.results[i] for i in step_ids if i in self.results}

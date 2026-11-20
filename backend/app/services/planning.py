"""Planning workflow: Plan -> Execute (topological order) -> Review -> optional Replan."""
from app.agents import CriticAgent, ExecutorAgent, LLMClient, PlannerAgent
from app.schemas.planning import PlanningResponse, Review, Step
from app.services.blackboard import Blackboard


class PlanError(ValueError):
    """The plan cannot be executed (cycle, missing or duplicate step)."""


def topo_sort(steps: list[Step]) -> list[Step]:
    ids = [s.id for s in steps]
    if len(ids) != len(set(ids)):
        raise PlanError(f"计划中存在重复的步骤 id: {ids}")
    missing = {d for s in steps for d in s.depends_on if d not in ids}
    if missing:
        raise PlanError(f"计划依赖了不存在的步骤: {sorted(missing)}")
    done: set[int] = set()
    ordered: list[Step] = []
    while len(ordered) < len(steps):
        ready = [s for s in steps if s.id not in done and all(d in done for d in s.depends_on)]
        if not ready:
            raise PlanError("计划中存在循环依赖")
        for s in ready:
            ordered.append(s)
            done.add(s.id)
    return ordered


class PlanningService:
    def __init__(self, llm: LLMClient, provider: str = "custom", max_rounds: int = 2):
        self.planner = PlannerAgent(llm)
        self.executor = ExecutorAgent(llm)
        self.critic = CriticAgent(llm)
        self.provider = provider
        self.max_rounds = max_rounds

    def run(self, goal: str) -> PlanningResponse:
        board = Blackboard(goal=goal)
        feedback = ""
        steps: list[Step] = []
        review = Review(approved=False)
        rounds = 0
        for rounds in range(1, self.max_rounds + 1):
            steps = topo_sort(self.planner.plan(goal, feedback))
            board.post("planner", "plan", [s.model_dump() for s in steps])
            board.results = {}
            for step in steps:
                result = self.executor.execute(goal, step, board.results_for(step.depends_on))
                board.results[step.id] = result
                board.post("executor", "result", {"step": step.id, "result": result})
            review = self.critic.review(goal, board.results)
            board.post("critic", "review", review.model_dump())
            if review.approved:
                break
            feedback = review.feedback
        return PlanningResponse(
            goal=goal, provider=self.provider, approved=review.approved, rounds=rounds,
            steps=steps, results=board.results, review=review, events=board.events,
        )

from pydantic import ValidationError

from app.agents.base import Agent
from app.agents.llm import LLMError
from app.schemas.planning import Review


class CriticAgent(Agent):
    """Review results; a rejection sends feedback back to the planner (reflection / replanning)."""

    name = "critic"
    role_tag = "critic"
    system_prompt = (
        "你是审查者。判断执行结果是否达成目标。\n"
        '只输出 JSON，格式：{"approved": true, "feedback": "..."}'
    )

    def review(self, goal: str, results: dict[int, str]) -> Review:
        body = "\n".join(f"步骤{i}: {r}" for i, r in results.items())
        data = self.ask_json(f"目标：{goal}\n执行结果：\n{body}")
        try:
            return Review.model_validate(data)
        except ValidationError as error:
            raise LLMError(f"critic 输出结构不符合要求: {data}") from error

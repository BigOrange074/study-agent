from pydantic import ValidationError

from app.agents.base import Agent
from app.agents.llm import LLMError
from app.schemas.planning import Step


class PlannerAgent(Agent):
    """Decompose a goal into dependent steps (task decomposition)."""

    name = "planner"
    role_tag = "planner"
    system_prompt = (
        "你是学习规划助手中的任务规划者。把用户目标拆解为 3-7 个可执行步骤，步骤之间可以有依赖。\n"
        '只输出 JSON，格式：{"steps": [{"id": 1, "description": "...", "depends_on": []}]}'
    )

    def plan(self, goal: str, feedback: str = "") -> list[Step]:
        prompt = f"目标：{goal}"
        if feedback:
            prompt += f"\n上一版结果的审查反馈，请据此修订计划：{feedback}"
        data = self.ask_json(prompt)
        try:
            return [Step.model_validate(s) for s in data["steps"]]
        except (KeyError, TypeError, ValidationError) as error:
            raise LLMError(f"planner 输出结构不符合要求: {data}") from error

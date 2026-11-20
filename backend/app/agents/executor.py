from app.agents.base import Agent
from app.schemas.planning import Step


class ExecutorAgent(Agent):
    """Execute one step. Tools (search, code, server commands) can be added here later."""

    name = "executor"
    role_tag = "executor"
    system_prompt = "你是执行者。根据总目标、当前步骤和前置步骤的结果，完成当前步骤，直接给出简洁的结果。"

    def execute(self, goal: str, step: Step, context: dict[int, str]) -> str:
        ctx = "\n".join(f"- 步骤{i}结果: {r}" for i, r in context.items()) or "（无）"
        return self.ask(f"总目标：{goal}\n前置结果：\n{ctx}\n当前步骤：{step.description}")

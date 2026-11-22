"""第三步：用户选定资源后，结合目标和用户上下文，产出具体的学习计划。"""
from app.agents.progress import tool_call
from app.config import get_llm_provider
from app.schemas.onboarding import LearningPlan, ResourceOption

_SYSTEM_PROMPT = (
    "你是学习规划助手的计划制定者。用户已经从推荐列表里选定了一个或多个学习资源。\n"
    "请结合学习目标、用户上下文和选中的资源，制定 3-6 个循序渐进、可执行的学习步骤，"
    "步骤之间可以有依赖关系（depends_on）。如果某一步骤是围绕某个选中的资源展开，"
    "把该资源的 option_id 填入 resource_ref，否则留空。"
    "每一步都要给 estimated_minutes：这一步大约要花多少分钟完成（5-600 之间的整数，"
    "参考资源时长和任务量给出合理估计，不要都填一样的数字）。"
    "summary 用一两句话概括整体计划。"
)


class GoalPlannerAgent:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or get_llm_provider()).lower()

    def plan(
        self, normalized_goal: str, user_context_summary: str, selected: list[ResourceOption]
    ) -> LearningPlan:
        with tool_call("goal_planner", "GoalPlannerAgent · 生成学习计划", detail=f"基于 {len(selected)} 个已选资源") as call:
            if self.provider == "mock":
                plan = self._plan_mock(normalized_goal, selected)
            else:
                plan = self._plan_llm(normalized_goal, user_context_summary, selected)
            call.result = f"共 {len(plan.steps)} 个学习步骤"
            return plan

    def _plan_mock(self, normalized_goal: str, selected: list[ResourceOption]) -> LearningPlan:
        steps = [{"id": 1, "description": f"明确目标并了解整体路线：{normalized_goal}", "depends_on": []}]
        for i, option in enumerate(selected, start=2):
            steps.append({
                "id": i,
                "description": f"使用《{option.title}》（{option.source}）学习并完成练习",
                "depends_on": [i - 1],
                "resource_ref": option.option_id,
            })
        steps.append({
            "id": len(steps) + 1,
            "description": "综合练习，回顾并查漏补缺",
            "depends_on": [len(steps)],
        })
        return LearningPlan(
            goal=normalized_goal,
            selected_options=[o.option_id for o in selected],
            steps=steps,
            summary=f"mock: 围绕「{normalized_goal}」，依次学习所选的 {len(selected)} 个资源并做综合练习。",
        )

    def _plan_llm(
        self, normalized_goal: str, user_context_summary: str, selected: list[ResourceOption]
    ) -> LearningPlan:
        from langchain_core.prompts import ChatPromptTemplate

        from app.agents.llm_factory import structured

        selected_text = "\n".join(
            f"- id={o.option_id} 《{o.title}》（{o.type}，{o.source}）：{o.reason}" for o in selected
        )
        prompt = ChatPromptTemplate.from_messages([
            ("system", _SYSTEM_PROMPT),
            ("human", "学习目标：{goal}\n用户情况：{context}\n已选资源：\n{selected}"),
        ])
        chain = prompt | structured(LearningPlan)
        plan = chain.invoke({"goal": normalized_goal, "context": user_context_summary, "selected": selected_text})
        # 保证 selected_options 与实际传入的选择一致，不依赖模型是否如实回填。
        plan.selected_options = [o.option_id for o in selected]
        return plan

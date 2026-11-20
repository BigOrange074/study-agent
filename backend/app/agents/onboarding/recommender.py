"""第二步：规划检索（用户上下文 + 外部资源），综合后生成供用户选择的推荐列表。

链接、来源、标题等"事实字段"始终来自检索结果本身（retrieval.py），模型只负责挑选、
排序并结合用户上下文写出 key_points / reason，不会被允许改写或编造链接。
"""
from app.agents.onboarding.retrieval import search_external_resources, search_user_context
from app.config import get_llm_provider
from app.schemas.onboarding import (
    AnnotationResult,
    ExternalResource,
    RecommendationResult,
    ResourceOption,
    SearchPlan,
    UserContextSnippet,
)

_SEARCH_PLAN_SYSTEM_PROMPT = (
    "你是学习规划助手的检索规划员。根据用户的学习目标，规划两类检索：\n"
    "1) 查询用户自身信息/历史上下文的 query（1 个）；\n"
    "2) 查询外部课程、视频、书籍等资源的 query（1-3 个，可以从不同角度/子方向切入）。"
)

_ANNOTATE_SYSTEM_PROMPT = (
    "你是学习规划助手的推荐员。你会拿到用户的学习目标、用户自身上下文，以及若干候选资源"
    "（标题、类型、来源、简介，由检索系统提供，你不能修改或编造这些事实信息）。\n"
    "请为每个候选资源写 2-3 条 key_points 和一句 reason，结合用户的基础、时间和偏好说明"
    "这个资源是否适合、适合在什么阶段使用。user_context_summary 用一句话概括用户的情况。"
)


class RecommenderAgent:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or get_llm_provider()).lower()

    def recommend(self, normalized_goal: str, qa_history: list[dict]) -> RecommendationResult:
        search_plan = self._plan_search(normalized_goal, qa_history)
        user_context = search_user_context(search_plan.user_context_query)
        candidates: list[ExternalResource] = []
        for query in search_plan.external_queries:
            candidates.extend(search_external_resources(query))
        annotation = self._annotate(normalized_goal, user_context, candidates)
        return self._merge(normalized_goal, annotation, candidates)

    # -- 第一小步：规划搜索 --------------------------------------------------

    def _plan_search(self, normalized_goal: str, qa_history: list[dict]) -> SearchPlan:
        if self.provider == "mock":
            return SearchPlan(
                user_context_query=normalized_goal,
                external_queries=[normalized_goal, f"{normalized_goal} 入门"],
            )
        from langchain_core.prompts import ChatPromptTemplate

        from app.agents.onboarding.llm_factory import structured

        prompt = ChatPromptTemplate.from_messages([
            ("system", _SEARCH_PLAN_SYSTEM_PROMPT),
            ("human", "学习目标：{goal}"),
        ])
        chain = prompt | structured(SearchPlan)
        return chain.invoke({"goal": normalized_goal})

    # -- 第二小步：综合用户上下文 + 候选资源，生成点评 -------------------------

    def _annotate(
        self, normalized_goal: str, user_context: list[UserContextSnippet], candidates: list[ExternalResource]
    ) -> AnnotationResult:
        if self.provider == "mock":
            return AnnotationResult(
                user_context_summary="；".join(c.content for c in user_context) or "（无用户上下文）",
                annotations=[
                    {
                        "resource_id": c.resource_id,
                        "key_points": [f"类型：{c.type}", f"来源：{c.source}"],
                        "reason": f"mock: 结合「{normalized_goal}」和当前用户情况推荐该资源",
                    }
                    for c in candidates
                ],
            )
        from langchain_core.prompts import ChatPromptTemplate

        from app.agents.onboarding.llm_factory import structured

        candidates_text = "\n".join(
            f"- id={c.resource_id} 标题={c.title} 类型={c.type} 来源={c.source} 简介={c.summary}"
            for c in candidates
        )
        context_text = "\n".join(f"- {c.source}: {c.content}" for c in user_context) or "（无）"
        prompt = ChatPromptTemplate.from_messages([
            ("system", _ANNOTATE_SYSTEM_PROMPT),
            ("human", "学习目标：{goal}\n用户上下文：\n{context}\n候选资源：\n{candidates}"),
        ])
        chain = prompt | structured(AnnotationResult)
        return chain.invoke({"goal": normalized_goal, "context": context_text, "candidates": candidates_text})

    # -- 合并：事实字段来自候选资源，点评字段来自上一步 ------------------------

    def _merge(
        self, normalized_goal: str, annotation: AnnotationResult, candidates: list[ExternalResource]
    ) -> RecommendationResult:
        by_id = {c.resource_id: c for c in candidates}
        options = []
        for item in annotation.annotations:
            candidate = by_id.get(item.resource_id)
            if candidate is None:  # 模型编造了不存在的 id，直接丢弃这一条，不影响其余结果
                continue
            options.append(
                ResourceOption(
                    option_id=candidate.resource_id,
                    title=candidate.title,
                    type=candidate.type,
                    source=candidate.source,
                    url=candidate.url,
                    key_points=item.key_points,
                    reason=item.reason,
                )
            )
        return RecommendationResult(
            normalized_goal=normalized_goal,
            user_context_summary=annotation.user_context_summary,
            options=options,
        )

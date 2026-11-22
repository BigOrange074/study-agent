"""学习工作台的辅导 Agent：知道当前计划/进度/正在做的步骤，纯问答 + 顺手记笔记。

和 onboarding 的 ClarifierAgent/RecommenderAgent/GoalPlannerAgent 用同一种风格
（plain class + provider + mock 分支 + llm_factory.structured()），不是
agents/base.py 的原生 Agent 基类——这是 onboarding 一脉已经建立、偏离基类约定的
子约定，同一个 LLM 后端继续沿用同一套调用方式，不混用两套。

本轮明确不做的事：不触发 agents/learning.py 的出题逻辑（那套依赖已上传材料提取的
知识点，和这里"任意话题辅导"的场景不匹配），辅导就是纯问答 + 记笔记。
"""
from app.config import get_llm_provider
from app.schemas.study_plan import TutorTurn

_SYSTEM_PROMPT = (
    "你是学习工作台里的辅导老师，陪用户执行一份已经生成好的学习计划。\n"
    "你会拿到：学习目标、计划摘要、整体进度、当前正在做的步骤，以及最近几轮对话。\n"
    "结合这些回答用户的问题、答疑、给出具体建议；不要重新规划或推翻已有的计划，"
    "那是另一个流程的事。\n"
    "如果用户这句话清楚体现出对某个知识点的掌握或者一个具体的误区，用一句话写进 note；"
    "其余大多数情况 note 留空字符串，不要为了填内容而勉强总结。"
)


class TutorAgent:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or get_llm_provider()).lower()

    def reply(self, context: str, history: list[dict], message: str) -> TutorTurn:
        if self.provider == "mock":
            return self._reply_mock(context, message)
        return self._reply_llm(context, history, message)

    def _reply_mock(self, context: str, message: str) -> TutorTurn:
        first_line = context.splitlines()[0] if context else ""
        return TutorTurn(reply=f"mock: 收到「{message}」。{first_line}", note="")

    def _reply_llm(self, context: str, history: list[dict], message: str) -> TutorTurn:
        from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

        from app.agents.llm_factory import structured

        prompt = ChatPromptTemplate.from_messages([
            ("system", _SYSTEM_PROMPT),
            ("human", "当前计划上下文：\n{context}"),
            MessagesPlaceholder("history"),
            ("human", "{message}"),
        ])
        # LangChain 的 MessagesPlaceholder 接受 (role, content) 元组，role 用 "human"/"ai"。
        lc_history = [("human" if h["role"] == "user" else "ai", h["text"]) for h in history]
        chain = prompt | structured(TutorTurn)
        return chain.invoke({"context": context, "history": lc_history, "message": message})

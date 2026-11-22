"""Onboarding 编排：接收目标 -> 澄清追问 -> 规划检索并推荐 -> 用户选择 -> 产出学习计划。

会话状态目前保存在进程内的字典里（重启即丢失），这是为了先打通最小链路；
后续要换成持久化存储时，只需要替换 _SESSIONS 的读写，Service 的方法签名不用变。
"""
import uuid
from dataclasses import dataclass, field

from app.agents.onboarding import ClarifierAgent, GoalPlannerAgent, RecommenderAgent
from app.schemas.onboarding import (
    ClarifyStageResponse,
    LearningPlan,
    PlanStageResponse,
    RecommendationResult,
    RecommendStageResponse,
)
from app.services import study_plan as study_plan_service

MAX_CLARIFY_ROUNDS = 1  # 最简单路径：最多追问一轮，之后不管是否完善都继续往下走


class OnboardingError(ValueError):
    """会话不存在、阶段不对，或用户选择了不存在的选项。"""


@dataclass
class _Session:
    id: str
    raw_goal: str
    stage: str = "clarifying"  # clarifying -> recommending -> selecting -> done
    qa_history: list[dict] = field(default_factory=list)
    pending_questions: list[str] = field(default_factory=list)
    clarify_rounds: int = 0
    normalized_goal: str = ""
    recommendation: RecommendationResult | None = None
    plan: LearningPlan | None = None


_SESSIONS: dict[str, _Session] = {}


class OnboardingService:
    def __init__(self, provider: str | None = None):
        self.clarifier = ClarifierAgent(provider)
        self.recommender = RecommenderAgent(provider)
        self.goal_planner = GoalPlannerAgent(provider)

    def start(self, goal: str) -> ClarifyStageResponse | RecommendStageResponse:
        session = _Session(id=str(uuid.uuid4()), raw_goal=goal)
        _SESSIONS[session.id] = session
        check = self.clarifier.check(goal, [])
        if check.needs_clarification and check.questions and session.clarify_rounds < MAX_CLARIFY_ROUNDS:
            session.pending_questions = check.questions
            session.clarify_rounds += 1
            return ClarifyStageResponse(
                session_id=session.id, questions=check.questions, question_options=check.question_options
            )
        session.normalized_goal = check.normalized_goal
        return self._recommend(session)

    def clarify(self, session_id: str, answers: list[str]) -> ClarifyStageResponse | RecommendStageResponse:
        session = self._get_session(session_id)
        if session.stage != "clarifying":
            raise OnboardingError(f"会话当前处于 {session.stage} 阶段，不接受追问回答")
        for question, answer in zip(session.pending_questions, answers):
            session.qa_history.append({"question": question, "answer": answer})
        check = self.clarifier.check(session.raw_goal, session.qa_history)
        if check.needs_clarification and check.questions and session.clarify_rounds < MAX_CLARIFY_ROUNDS:
            session.pending_questions = check.questions
            session.clarify_rounds += 1
            return ClarifyStageResponse(
                session_id=session.id, questions=check.questions, question_options=check.question_options
            )
        session.normalized_goal = check.normalized_goal
        return self._recommend(session)

    def select(self, session_id: str, option_ids: list[str]) -> PlanStageResponse:
        session = self._get_session(session_id)
        if session.stage != "selecting" or session.recommendation is None:
            raise OnboardingError(f"会话当前处于 {session.stage} 阶段，还不能选择资源")
        by_id = {o.option_id: o for o in session.recommendation.options}
        missing = [oid for oid in option_ids if oid not in by_id]
        if missing:
            raise OnboardingError(f"选择了不存在的 option_id: {missing}")
        selected = [by_id[oid] for oid in option_ids]
        plan = self.goal_planner.plan(session.normalized_goal, session.recommendation.user_context_summary, selected)
        session.plan = plan
        session.stage = "done"
        # 计划一生成就自动变成工作台的「当前生效计划」，旧计划自动归档——不需要用户再手动应用一次。
        study_plan_service.adopt_plan(session.normalized_goal, plan, {o.option_id: o for o in selected})
        return PlanStageResponse(session_id=session.id, plan=plan)

    def _recommend(self, session: _Session) -> RecommendStageResponse:
        result = self.recommender.recommend(session.normalized_goal, session.qa_history)
        session.recommendation = result
        session.stage = "selecting"
        return RecommendStageResponse(
            session_id=session.id,
            normalized_goal=result.normalized_goal,
            user_context_summary=result.user_context_summary,
            options=result.options,
        )

    @staticmethod
    def _get_session(session_id: str) -> _Session:
        session = _SESSIONS.get(session_id)
        if session is None:
            raise OnboardingError(f"会话不存在或已过期: {session_id}")
        return session

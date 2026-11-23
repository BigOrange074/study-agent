"""Onboarding 编排：接收目标 -> 澄清追问 -> 规划检索并推荐 -> 用户选择 -> 产出学习计划。

会话状态持久化在 onboarding_sessions 表里（见 models/onboarding.py），不再是进程内存字典——
重启服务、或者以后要做"节点检测没过、回头重新 onboarding 一次"这类跨流程联动时，都不会因为
内存态丢失而断掉。OnboardingService 的方法签名和返回值和持久化之前完全一致，调用方不用改。
"""
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.agents.onboarding import ClarifierAgent, GoalPlannerAgent, RecommenderAgent
from app.db import get_connection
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class _Session:
    """内存里的工作对象：从 onboarding_sessions 表读出来用，改完再整条写回去。"""

    id: str
    raw_goal: str
    stage: str = "clarifying"  # clarifying -> selecting -> done
    qa_history: list[dict] = field(default_factory=list)
    pending_questions: list[str] = field(default_factory=list)
    clarify_rounds: int = 0
    normalized_goal: str = ""
    recommendation: RecommendationResult | None = None
    plan: LearningPlan | None = None


def _create_session(raw_goal: str) -> _Session:
    session = _Session(id=str(uuid.uuid4()), raw_goal=raw_goal)
    now = _now()
    with get_connection() as connection:
        connection.execute(
            """INSERT INTO onboarding_sessions
               (id, raw_goal, stage, qa_history, pending_questions, clarify_rounds,
                normalized_goal, recommendation, plan, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)""",
            (session.id, session.raw_goal, session.stage, "[]", "[]", 0, "", now, now),
        )
    return session


def _load_session(session_id: str) -> _Session:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM onboarding_sessions WHERE id = ?", (session_id,)
        ).fetchone()
    if row is None:
        raise OnboardingError(f"会话不存在或已过期: {session_id}")
    return _Session(
        id=row["id"],
        raw_goal=row["raw_goal"],
        stage=row["stage"],
        qa_history=json.loads(row["qa_history"]),
        pending_questions=json.loads(row["pending_questions"]),
        clarify_rounds=row["clarify_rounds"],
        normalized_goal=row["normalized_goal"],
        recommendation=RecommendationResult.model_validate_json(row["recommendation"])
        if row["recommendation"]
        else None,
        plan=LearningPlan.model_validate_json(row["plan"]) if row["plan"] else None,
    )


def _save_session(session: _Session) -> None:
    with get_connection() as connection:
        connection.execute(
            """UPDATE onboarding_sessions SET
               stage = ?, qa_history = ?, pending_questions = ?, clarify_rounds = ?,
               normalized_goal = ?, recommendation = ?, plan = ?, updated_at = ?
               WHERE id = ?""",
            (
                session.stage,
                json.dumps(session.qa_history, ensure_ascii=False),
                json.dumps(session.pending_questions, ensure_ascii=False),
                session.clarify_rounds,
                session.normalized_goal,
                session.recommendation.model_dump_json() if session.recommendation else None,
                session.plan.model_dump_json() if session.plan else None,
                _now(),
                session.id,
            ),
        )


class OnboardingService:
    def __init__(self, provider: str | None = None):
        self.clarifier = ClarifierAgent(provider)
        self.recommender = RecommenderAgent(provider)
        self.goal_planner = GoalPlannerAgent(provider)

    def start(self, goal: str) -> ClarifyStageResponse | RecommendStageResponse:
        session = _create_session(goal)
        check = self.clarifier.check(goal, [])
        if check.needs_clarification and check.questions and session.clarify_rounds < MAX_CLARIFY_ROUNDS:
            session.pending_questions = check.questions
            session.clarify_rounds += 1
            _save_session(session)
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
            _save_session(session)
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
        _save_session(session)
        # 计划一生成就自动变成工作台的「当前生效计划」，旧计划自动归档——不需要用户再手动应用一次。
        study_plan_service.adopt_plan(session.normalized_goal, plan, {o.option_id: o for o in selected})
        return PlanStageResponse(session_id=session.id, plan=plan)

    def _recommend(self, session: _Session) -> RecommendStageResponse:
        result = self.recommender.recommend(session.normalized_goal, session.qa_history)
        session.recommendation = result
        session.stage = "selecting"
        _save_session(session)
        return RecommendStageResponse(
            session_id=session.id,
            normalized_goal=result.normalized_goal,
            user_context_summary=result.user_context_summary,
            options=result.options,
        )

    @staticmethod
    def _get_session(session_id: str) -> _Session:
        return _load_session(session_id)

"""持久化学习计划（工作台）的 pydantic 模型：onboarding 产出的 LearningPlan 被
services/study_plan.py 的 adopt_plan() 转存进 study_plan_* 表之后，工作台读写的
都是这里的模型，不再碰 onboarding 的 schemas。"""
from pydantic import BaseModel, Field


class PersistedStep(BaseModel):
    id: int
    step_no: int
    description: str
    depends_on: list[int] = Field(default_factory=list)
    resource_title: str | None = None
    resource_url: str | None = None
    resource_type: str | None = None
    estimated_minutes: int | None = None
    scheduled_date: str | None = None  # YYYY-MM-DD
    status: str  # todo | done
    completed_at: str | None = None
    actual_minutes: int | None = None


class PlanNote(BaseModel):
    id: int
    tag: str | None = None
    text: str
    created_at: str


class ChatMessage(BaseModel):
    role: str  # user | assistant
    text: str
    created_at: str


class DayFocus(BaseModel):
    date: str  # YYYY-MM-DD
    label: str  # 周几，中文
    minutes: int
    is_today: bool = False


class ActivePlanView(BaseModel):
    """GET /api/study-plan/active 的返回体；聚合逻辑都在 service 层算好，前端直接渲染。"""

    id: int
    goal: str
    summary: str
    created_at: str
    pinned: bool = False
    steps: list[PersistedStep]
    today_tasks: list[PersistedStep]
    notes: list[PlanNote]
    week_focus: list[DayFocus]  # 近 7 天，最后一条是今天
    completed_count: int
    total_count: int
    overall_percent: int


class PlanSummary(BaseModel):
    id: int
    goal: str
    status: str
    pinned: bool
    completed_count: int
    total_count: int
    overall_percent: int


class PinPlanRequest(BaseModel):
    pinned: bool


class CompleteStepRequest(BaseModel):
    actual_minutes: int | None = Field(default=None, ge=1, le=1000)


class TutorMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class TutorTurn(BaseModel):
    reply: str = Field(description="对用户这句话的回复，口语化、针对当前学习计划和步骤")
    note: str = Field(
        default="",
        description="如果用户这句话体现出明显的掌握或误区，用一句话记下来；没有就留空字符串",
    )

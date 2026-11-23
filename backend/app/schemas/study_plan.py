"""持久化学习计划（工作台）的 pydantic 模型：onboarding 产出的 LearningPlan 被
services/study_plan.py 的 adopt_plan() 转存进 study_plan_* 表之后，工作台读写的
都是这里的模型，不再碰 onboarding 的 schemas。"""
from pydantic import BaseModel, Field


class PersistedStep(BaseModel):
    id: int
    plan_id: int
    step_no: int
    description: str
    depends_on: list[int] = Field(default_factory=list)
    resource_id: int | None = None  # 能解析到 resources 表主键时才有值，供节点检测判断轨道
    resource_title: str | None = None
    resource_url: str | None = None
    resource_type: str | None = None
    resource_summary: str | None = None
    resource_key_points: list[str] = Field(default_factory=list)
    estimated_minutes: int | None = None
    scheduled_date: str | None = None  # YYYY-MM-DD
    status: str  # todo | done
    completed_at: str | None = None
    actual_minutes: int | None = None
    inserted_reason: str | None = None  # 非空 = 节点检测没通过时自动插入的补救步骤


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
    """单个计划的完整视图（GET /api/study-plan/active 兼容端点、GET /api/study-plan/plans/{id}
    的返回体）；聚合逻辑都在 service 层算好，前端直接渲染。"""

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
    """GET /api/study-plan/plans 的列表项：多计划并行时侧栏的计划列表用，只含进度摘要，
    不含完整步骤数据。置顶（pinned）影响排序，不影响"是否同时生效"——多计划并行下没有
    "切换唯一 active 计划"这个概念，每条摘要本身就是一条当前生效的计划。"""

    id: int
    goal: str
    summary: str
    created_at: str
    pinned: bool
    completed_count: int
    total_count: int
    overall_percent: int


class TodayStepItem(PersistedStep):
    """GET /api/study-plan/today 的列表项：跨所有生效计划合并"今日安排"时，
    每条步骤额外带上来源计划的目标，供前端展示小标签区分来自哪个计划。"""

    plan_goal: str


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


# ---- 节点掌握度检测（完成一个步骤后的快速检测，见 services/step_check.py） -------------

class CheckQuestionView(BaseModel):
    """展示给用户的题目：不含答案/解释，提交后才返回完整的 CheckGradeView。"""

    id: str
    kind: str  # choice | blank
    prompt: str
    options: list[str] = Field(default_factory=list)


class StepCheckView(BaseModel):
    id: str
    step_id: int
    track: str  # material | concept
    status: str  # answering | graded
    questions: list[CheckQuestionView]


class CheckGradeView(BaseModel):
    question_id: str
    correct: bool
    feedback: str


class InsertedStepView(BaseModel):
    """触发了自动插入补救步骤时附带的信息，前端据此提示"已为你安排一个补充步骤"。"""

    step: PersistedStep
    reason: str


class StepCheckResultView(BaseModel):
    id: str
    status: str  # graded
    grades: list[CheckGradeView]
    summary: str
    inserted_step: InsertedStepView | None = None


class SubmitCheckRequest(BaseModel):
    answers: dict[str, str]

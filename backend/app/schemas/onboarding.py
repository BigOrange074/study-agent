"""Pydantic schemas for the onboarding pipeline:
用户输入 -> 追问澄清 -> 规划检索(用户上下文 + 外部资源) -> 推荐资源供用户选择 -> 学习计划。
"""
from pydantic import BaseModel, Field


# ---- Clarifier ----------------------------------------------------------

class ClarificationCheck(BaseModel):
    normalized_goal: str = Field(description="结合原始输入和已有问答整理后的清晰学习目标")
    needs_clarification: bool = Field(description="是否还需要向用户追问")
    questions: list[str] = Field(default_factory=list, description="最多 3 个需要用户补充的问题")


# ---- Search planning & retrieval ----------------------------------------

class SearchPlan(BaseModel):
    """Agent 自己规划的检索方案：既搜用户自身信息，也搜外部资源。"""

    user_context_query: str = Field(description="用于检索用户自身信息/历史上下文的查询")
    external_queries: list[str] = Field(description="用于检索外部课程/视频/书籍等资源的查询，1-3 个")


class UserContextSnippet(BaseModel):
    """检索用户自身上下文的结果（当前为模拟实现，未来接入真实的用户画像/学习记录数据库）。"""

    source: str
    content: str


class ExternalResource(BaseModel):
    """检索外部资源的结果（当前为模拟实现，未来由爬虫/搜索服务提供）。
    链接、来源等字段来自检索结果本身，不会交给大模型随意改写，避免模型编造链接。"""

    resource_id: str
    title: str
    type: str  # course / video / book / article ...
    source: str
    url: str
    summary: str


# ---- Recommendation (呈现给用户做选择) -----------------------------------

class ResourceOption(BaseModel):
    """最终展示给用户选择的一个选项：链接/来源来自检索结果，reason/key_points 由模型结合用户上下文生成。"""

    option_id: str
    title: str
    type: str
    source: str
    url: str
    key_points: list[str]
    reason: str


class CandidateAnnotation(BaseModel):
    """模型对单个候选资源给出的点评，不包含链接等事实字段，避免模型编造。"""

    resource_id: str
    key_points: list[str] = Field(description="2-3 条关于该资源的关键信息")
    reason: str = Field(description="结合用户上下文，为什么推荐或不推荐这个资源")


class AnnotationResult(BaseModel):
    user_context_summary: str = Field(description="对检索到的用户上下文的一句话总结")
    annotations: list[CandidateAnnotation]


class RecommendationResult(BaseModel):
    normalized_goal: str
    user_context_summary: str
    options: list[ResourceOption]


# ---- Final learning plan --------------------------------------------------

class PlanStep(BaseModel):
    id: int
    description: str
    depends_on: list[int] = Field(default_factory=list)
    resource_ref: str | None = Field(default=None, description="关联的 option_id，如果该步骤围绕某个资源展开")


class LearningPlan(BaseModel):
    goal: str
    selected_options: list[str]
    steps: list[PlanStep]
    summary: str


# ---- API request / response -----------------------------------------------

class StartRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)


class ClarifyRequest(BaseModel):
    session_id: str
    answers: list[str] = Field(min_length=1)


class SelectRequest(BaseModel):
    session_id: str
    option_ids: list[str] = Field(min_length=1)


class ClarifyStageResponse(BaseModel):
    session_id: str
    stage: str = "clarify"
    questions: list[str]


class RecommendStageResponse(BaseModel):
    session_id: str
    stage: str = "recommend"
    normalized_goal: str
    user_context_summary: str
    options: list[ResourceOption]


class PlanStageResponse(BaseModel):
    session_id: str
    stage: str = "plan"
    plan: LearningPlan

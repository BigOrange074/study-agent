"""学习画像的请求、推断及证据引用结构。"""

from typing import Literal

from pydantic import BaseModel, Field


class ProfileRequest(BaseModel):
    query: str | list[str] | None = None
    include_details: bool = False


class ProfileFinding(BaseModel):
    topic: str
    assessment: str
    reasoning_summary: str
    evidence_refs: list[str] = Field(min_length=1)
    uncertainty: str


class PlanningConsideration(BaseModel):
    suggestion: str
    evidence_refs: list[str] = Field(min_length=1)


class ProfileInference(BaseModel):
    summary: str = Field(
        default="", description="约150字的整体学习画像，综合学习范围、表现和优先方向"
    )
    expanded_keywords: list[str]
    material_summary: str
    learning_context: str
    findings: list[ProfileFinding]
    planning_considerations: list[PlanningConsideration]
    missing_information: list[str]


class ProfileResponse(ProfileInference):
    mode: Literal["overall", "focused"]
    original_query: list[str]
    generated_at: str
    sources_consulted: list[str]
    tool_calls: list[dict] | None = None
    evidence: list[dict] | None = None

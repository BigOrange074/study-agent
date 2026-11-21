from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class KnowledgeDraft(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    explanation: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


class Extraction(BaseModel):
    points: list[KnowledgeDraft] = Field(min_length=1, max_length=20)


class Question(BaseModel):
    knowledge_id: int
    kind: Literal["choice", "blank"]
    prompt: str = Field(min_length=1)
    options: list[str] = Field(default_factory=list)
    answer: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    adaptation: str = Field(
        default="", description="若使用了上轮建议，说明本题如何验证该误解；无建议则为空"
    )

    @model_validator(mode="after")
    def valid_choice(self):
        if self.kind == "choice" and (
            len(self.options) != 4 or self.answer not in ["A", "B", "C", "D"]
        ):
            raise ValueError("选择题必须包含四个选项，答案为 A/B/C/D")
        if self.kind == "blank" and self.options:
            raise ValueError("填空题不应有选项")
        return self


class QuizDraft(BaseModel):
    questions: list[Question] = Field(min_length=1, max_length=5)


class Grade(BaseModel):
    question_id: str
    correct: bool
    feedback: str = Field(min_length=1)
    possible_misunderstanding: str = ""
    next_check: str = ""
    question_suggestion: str = ""


class Report(BaseModel):
    grades: list[Grade] = Field(min_length=1, max_length=5)
    summary: str = Field(min_length=1)
    advice: str = Field(min_length=1)


class QuizRequest(BaseModel):
    resource_id: int
    count: int = Field(default=5, ge=1, le=5)


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, str]

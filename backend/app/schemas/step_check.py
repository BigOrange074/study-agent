"""study_plan 节点检测（出题/评分）的 pydantic 模型。

只给"轨道 B"（没有可提取正文的外部资源，比如 YouTube 视频）用：字段含义和
schemas/learning.py 的 Question/Grade/Report 基本一致（尤其是三个可解释性字段
possible_misunderstanding/next_check/question_suggestion，直接沿用同一套设计），唯一的
区别是不要求 evidence 逐字摘录原文——这里确实没有原文可摘，诚实地降级，不冒充轨道 A
（learning.py 复用的材料练习流水线）的"原文依据"承诺。

轨道 A 直接复用 learning.py 的 Question/Grade/Report + create_quiz/submit，不需要这里的模型。
"""
from pydantic import BaseModel, Field, model_validator


class StepCheckQuestion(BaseModel):
    concept_name: str = Field(description="这道题考察的概念名称，用于记录/查询跨来源统一的掌握度")
    kind: str = Field(description="choice（选择题）或 blank（填空题）")
    prompt: str = Field(min_length=1)
    options: list[str] = Field(default_factory=list)
    answer: str = Field(min_length=1)
    explanation: str = Field(min_length=1, description="依据资源简介/要点给出的解释，不是原文摘录")

    @model_validator(mode="after")
    def valid_choice(self):
        if self.kind not in ("choice", "blank"):
            raise ValueError("kind 必须是 choice 或 blank")
        if self.kind == "choice" and (len(self.options) != 4 or self.answer not in ["A", "B", "C", "D"]):
            raise ValueError("选择题必须包含四个选项，答案为 A/B/C/D")
        if self.kind == "blank" and self.options:
            raise ValueError("填空题不应有选项")
        return self


class StepCheckDraft(BaseModel):
    questions: list[StepCheckQuestion] = Field(min_length=1, max_length=2)  # 轻量检测，不是完整考试


class StepCheckGrade(BaseModel):
    question_id: str
    correct: bool
    feedback: str = Field(min_length=1)
    possible_misunderstanding: str = ""
    next_check: str = ""
    question_suggestion: str = ""


class StepCheckReport(BaseModel):
    grades: list[StepCheckGrade] = Field(min_length=1, max_length=2)
    summary: str = Field(min_length=1)

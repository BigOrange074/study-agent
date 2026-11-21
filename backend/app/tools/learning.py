"""Invocation-scoped read tools. No arbitrary IDs, SQL, paths or write access."""

from langchain_core.tools import tool


def quiz_tools(points: list[dict], history: list[dict]):
    @tool
    def sample_knowledge() -> list[dict]:
        """获取已加权抽取的知识点、依据、统计及评估 Agent 留下的 practice_guidance（如有）。建议含来源轮次、可能误解和下次检测目标。重复调用返回相同结果。"""
        return points

    @tool
    def read_question_history() -> list[dict]:
        """读取本轮知识点最近出现的题干，出题时尽量避免重复。最多返回最近二十道。"""
        return history

    return [sample_knowledge, read_question_history]


def assessment_tools(questions: list[dict], answers: dict[str, str], points: list[dict]):
    @tool
    def read_submission() -> dict:
        """读取本轮全部题目、参考答案、用户作答及关联知识点原文。无参数，不能访问别的答卷。"""
        return {"questions": questions, "answers": answers, "knowledge": points}

    return [read_submission]

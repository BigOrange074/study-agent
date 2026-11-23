"""study_plan 节点检测（轨道 B）的只读工具：和 tools/learning.py 的 @tool 写法一致，
每次调用都是"调用范围内固定的闭包数据"，不接受任意参数、不能访问别的步骤或别的检测。"""
from langchain_core.tools import tool


def step_quiz_tools(step_context: dict):
    @tool
    def read_step_context() -> dict:
        """获取当前学习步骤的描述、关联资源的简介和要点（没有原文，只有这些）。"""
        return step_context

    return [read_step_context]


def step_assessment_tools(questions: list[dict], answers: dict[str, str]):
    @tool
    def read_step_submission() -> dict:
        """读取本轮检测的全部题目、参考答案及用户作答。无参数，不能访问别的检测。"""
        return {"questions": questions, "answers": answers}

    return [read_step_submission]

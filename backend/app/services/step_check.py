"""study_plan 节点检测：完成一个步骤后，自动判断走材料练习的完整流水线（轨道 A）还是
依据资源简介出题的轻量检测（轨道 B），评分后把掌握度写回统一的 concept_mastery（见
services/mastery.py），如果本轮检测明显没通过，自动插入一个带解释的补救步骤。

轨道选择是服务层写死的确定性规则，不是模型决定："这一步关联的资源已经入库、是上传材料、
且已经提取完知识点" 走轨道 A（完全复用 services/learning.py 的 create_quiz/get_quiz/submit，
不重新实现一遍）；否则只要步骤描述或资源简介/要点里有点内容可用就走轨道 B（新的、更轻量的
Agent，不冒充"原文依据"）；两者都没有就不提供检测——start_check 返回 None，前端不展示入口。

自动插入补救步骤的触发条件是写死的阈值（本轮错题数 ≥ 2 且答对比例 < 50%），不是 AI 自己
决定要不要插入、插得多激进——这是"科学、可解释、不要太跳跃"的硬约束：单次失手不触发，避免
抖动；触发时只插入一条紧邻的补救步骤，不重排计划其余部分。
"""
import json
from datetime import datetime, timezone
from uuid import uuid4

from app.agents.learning import run_agent
from app.agents.progress import tool_call
from app.db import get_connection
from app.schemas.step_check import StepCheckDraft, StepCheckReport
from app.schemas.study_plan import (
    CheckGradeView,
    CheckQuestionView,
    InsertedStepView,
    PersistedStep,
    StepCheckResultView,
    StepCheckView,
)
from app.services import learning, mastery
from app.services import resources as resource_service
from app.services import study_plan as study_plan_service
from app.services.study_plan import StudyPlanError
from app.tools.step_check import step_assessment_tools, step_quiz_tools


class StepCheckError(ValueError):
    """本轮检测的作答不完整、或提交的题目 id 与本轮题目对不上。"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _step_context(step: PersistedStep) -> dict:
    return {
        "description": step.description,
        "resource_title": step.resource_title,
        "resource_summary": step.resource_summary,
        "resource_key_points": step.resource_key_points,
    }


def _has_ready_material(step: PersistedStep) -> bool:
    """轨道 A 的判断条件：这一步关联的资源是不是已经入库的上传材料，且已经提取完知识点。"""
    if not step.resource_id:
        return False
    resource = resource_service.get_resource(step.resource_id)
    if not resource or resource["source"] != "upload":
        return False
    with get_connection() as connection:
        material_row = connection.execute(
            "SELECT status FROM learning_materials WHERE resource_id = ?", (step.resource_id,)
        ).fetchone()
    if not material_row or material_row["status"] != "ready":
        return False
    return bool(learning.points(step.resource_id))


def start_check(step_id: int) -> StepCheckView | None:
    """开始一次节点检测；没有可用素材时返回 None（前端据此不展示检测入口，不是报错）。"""
    step = study_plan_service.get_step(step_id)
    if _has_ready_material(step):
        return _start_material_check(step)
    if step.description or step.resource_summary or step.resource_key_points:
        return _start_concept_check(step)
    return None


def _start_material_check(step: PersistedStep) -> StepCheckView:
    quiz = learning.create_quiz(step.resource_id, count=3)
    check_id = uuid4().hex
    with get_connection() as connection:
        connection.execute(
            """INSERT INTO study_plan_checks (id, plan_id, step_id, track, quiz_ref, state, created_at)
               VALUES (?, ?, ?, 'material', ?, NULL, ?)""",
            (check_id, step.plan_id, step.id, quiz["id"], _now()),
        )
    return StepCheckView(
        id=check_id, step_id=step.id, track="material", status=quiz["status"],
        questions=[
            CheckQuestionView(id=q["id"], kind=q["kind"], prompt=q["prompt"], options=q.get("options", []))
            for q in quiz["questions"]
        ],
    )


def _start_concept_check(step: PersistedStep) -> StepCheckView:
    with tool_call("step_quiz", "节点检测 · 出题", detail=step.description[:80]) as call:
        output, _trace = run_agent(
            "step_quiz", step_quiz_tools(_step_context(step)), StepCheckDraft,
            "请依据步骤上下文生成 1-2 道快速检测题。",
        )
        call.result = f"生成 {len(output['questions'])} 道题"
    questions = output["questions"]
    for question in questions:
        question["id"] = uuid4().hex
    check_id = uuid4().hex
    state = {"status": "answering", "questions": questions}
    with get_connection() as connection:
        connection.execute(
            """INSERT INTO study_plan_checks (id, plan_id, step_id, track, quiz_ref, state, created_at)
               VALUES (?, ?, ?, 'concept', NULL, ?, ?)""",
            (check_id, step.plan_id, step.id, json.dumps(state, ensure_ascii=False), _now()),
        )
    return StepCheckView(
        id=check_id, step_id=step.id, track="concept", status="answering",
        questions=[
            CheckQuestionView(id=q["id"], kind=q["kind"], prompt=q["prompt"], options=q["options"])
            for q in questions
        ],
    )


def _get_check_row(check_id: str):
    with get_connection() as connection:
        row = connection.execute("SELECT * FROM study_plan_checks WHERE id = ?", (check_id,)).fetchone()
    if row is None:
        raise StudyPlanError(f"检测不存在: {check_id}")
    return row


def get_check(check_id: str) -> StepCheckView:
    row = _get_check_row(check_id)
    if row["track"] == "material":
        quiz = learning.get_quiz(row["quiz_ref"])
        questions = quiz["questions"]
        status = quiz["status"]
    else:
        state = json.loads(row["state"])
        questions = state["questions"]
        status = state["status"]
        if status == "answering":
            questions = [{k: v for k, v in q.items() if k not in ("answer", "explanation")} for q in questions]
    return StepCheckView(
        id=check_id, step_id=row["step_id"], track=row["track"], status=status,
        questions=[
            CheckQuestionView(id=q["id"], kind=q["kind"], prompt=q["prompt"], options=q.get("options", []))
            for q in questions
        ],
    )


def _maybe_insert_remedial_step(step: PersistedStep, grades: list[dict], concept_by_question: dict[str, str]):
    """评完分后统一走这个确定性判断（不分轨道，行为一致）：本轮答对比例 < 50% 且错题数 ≥ 2
    才触发，单次失手不触发，避免抖动；触发时只插入一条紧邻的补救步骤。"""
    total = len(grades)
    wrong = [g for g in grades if not g["correct"]]
    if not total or len(wrong) < 2 or (total - len(wrong)) / total >= 0.5:
        return None
    first_wrong = wrong[0]
    concept_name = concept_by_question.get(first_wrong["question_id"], "该知识点")
    misunderstanding = (first_wrong.get("possible_misunderstanding") or "").strip() or "存在理解偏差"
    description = (
        first_wrong.get("question_suggestion") or first_wrong.get("next_check") or f"复习「{concept_name}」相关内容"
    ).strip()
    reason = f"因为在检测里答错了关于『{concept_name}』的题目：{misunderstanding}"
    inserted_step = study_plan_service.insert_remedial_step(step.plan_id, step.id, description, reason)
    return InsertedStepView(step=inserted_step, reason=reason)


def submit_check(check_id: str, answers: dict[str, str]) -> StepCheckResultView:
    row = _get_check_row(check_id)
    step = study_plan_service.get_step(row["step_id"])
    if row["track"] == "material":
        grades, summary, concept_by_question = _submit_material(row, step, answers)
    else:
        grades, summary, concept_by_question = _submit_concept(row, answers)
    inserted = _maybe_insert_remedial_step(step, grades, concept_by_question)
    return StepCheckResultView(
        id=check_id, status="graded",
        grades=[CheckGradeView(question_id=g["question_id"], correct=g["correct"], feedback=g["feedback"]) for g in grades],
        summary=summary, inserted_step=inserted,
    )


def _submit_material(row, step: PersistedStep, answers: dict[str, str]):
    """轨道 A：完全复用现成的材料练习流水线；掌握度通过 learning.submit() 内部调用
    mastery.record_attempt() 自动写回 concept_mastery，这里不需要额外代码。"""
    state = learning.submit(row["quiz_ref"], answers)
    report = state["report"]
    knowledge = learning.points(step.resource_id)
    name_by_knowledge_id = {k["id"]: k["name"] for k in knowledge}
    knowledge_id_by_question = {q["id"]: q["knowledge_id"] for q in state["questions"]}
    concept_by_question = {
        qid: name_by_knowledge_id.get(knowledge_id_by_question.get(qid), "该知识点") for qid in knowledge_id_by_question
    }
    return report["grades"], report["summary"], concept_by_question


def _submit_concept(row, answers: dict[str, str]):
    """轨道 B：没有预先存在的 knowledge_points 行可以引用，评分时才现场
    mastery.resolve_concept() 解析/创建概念，再记一次作答。"""
    state = json.loads(row["state"])
    if state["status"] == "graded":
        # 重复提交：直接返回已存的结果，不重复计入掌握度（和 learning.submit 的幂等语义一致）。
        report = state["report"]
        concept_by_question = {q["id"]: q["concept_name"] for q in state["questions"]}
        return report["grades"], report["summary"], concept_by_question

    questions = state["questions"]
    if set(answers) != {q["id"] for q in questions}:
        raise StepCheckError("请完整回答本轮检测的题目")

    with tool_call("step_assessment", "节点检测 · 评分", detail=f"{len(questions)} 道题") as call:
        output, _trace = run_agent(
            "step_assessment", step_assessment_tools(questions, answers), StepCheckReport,
            "请读取本轮检测的题目与作答，逐题判分。",
        )
        call.result = f"完成 {len(output['grades'])} 题评分"
    grades = output["grades"]
    if {g["question_id"] for g in grades} != set(answers):
        raise StepCheckError("评分结果未准确覆盖本轮全部题目")

    concept_by_question = {q["id"]: q["concept_name"] for q in questions}
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for grade in grades:
            concept_id = mastery.resolve_concept(concept_by_question[grade["question_id"]], connection=connection)
            mastery.record_attempt(concept_id, grade["correct"], connection=connection)
        state["status"] = "graded"
        state["answers"] = answers
        state["report"] = output
        connection.execute(
            "UPDATE study_plan_checks SET state = ? WHERE id = ?",
            (json.dumps(state, ensure_ascii=False), row["id"]),
        )
    return grades, output["summary"], concept_by_question

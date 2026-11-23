"""材料、练习及反馈交接的编排；模型不直接修改数据库。"""

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.agents.learning import extract_knowledge, run_agent
from app.config import get_database_path
from app.db import get_connection
from app.schemas.learning import QuizDraft, Report
from app.schemas.resource import ResourceCreate
from app.services import mastery
from app.services.document_text import DocumentError, extract_text
from app.services.resources import create_resource, get_resource
from app.tools.learning import assessment_tools, quiz_tools

GUIDANCE_FIELDS = ("possible_misunderstanding", "next_check", "question_suggestion")


class LearningError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def upload(filename: str, raw: bytes) -> dict:
    """解析原文件并登记资源；模型提取是独立步骤，失败不需重新上传。"""
    try:
        content = extract_text(filename, raw)
    except DocumentError as exc:
        raise LearningError(str(exc)) from exc
    file_id = uuid4().hex
    folder = get_database_path().parent / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / (file_id + Path(filename).suffix.lower())
    stored.write_bytes(raw)
    resource = create_resource(
        ResourceCreate(
            source="upload",
            source_id=file_id,
            resource_type="document",
            url=f"/api/learning/files/{file_id}",
            title=Path(filename).name,
            content=content,
            metadata={
                "stored_filename": stored.name,
                "original_filename": Path(filename).name,
            },
        )
    )
    with get_connection() as db:
        db.execute(
            "INSERT INTO learning_materials(resource_id,filename) VALUES (?,?)",
            (resource["id"], stored.name),
        )
    return {"id": resource["id"], "title": resource["title"], "status": "pending"}


def materials() -> list[dict]:
    with get_connection() as db:
        return [
            dict(r)
            for r in db.execute("""SELECT r.id,r.title,m.status,
            (SELECT COUNT(*) FROM knowledge_points k WHERE k.resource_id=r.id) AS knowledge_count
            FROM resources r JOIN learning_materials m ON m.resource_id=r.id ORDER BY r.id DESC""")
        ]


def points(resource_id: int) -> list[dict]:
    """返回知识点统计和当前待验证建议，供页面及练习工具使用。
    attempts/errors/streak/weight 现在来自跨来源共享的 concept_mastery 表（见
    services/mastery.py）；这里用列别名把返回字典的形状保持和改造前完全一样，
    下游（create_quiz 的加权抽样、frontend/js/learning.js 的展示）不用跟着改。"""
    with get_connection() as db:
        result = [
            dict(r)
            for r in db.execute(
                """SELECT k.id, k.resource_id, k.name, k.explanation, k.evidence, k.concept_id,
                          m.attempts, m.errors, m.streak, m.weight, m.last_practiced
                   FROM knowledge_points k JOIN concept_mastery m ON m.concept_id = k.concept_id
                   WHERE k.resource_id=? ORDER BY k.id""",
                (resource_id,),
            )
        ]
        for point in result:
            row = db.execute(
                "SELECT * FROM learning_guidance WHERE knowledge_id=?", (point["id"],)
            ).fetchone()
            point["practice_guidance"] = (
                {
                    **json.loads(row["guidance"]),
                    "source_quiz_id": row["source_quiz_id"],
                    "source_question_id": row["source_question_id"],
                }
                if row
                else None
            )
        return result


def extract(resource_id: int) -> dict:
    """执行一次知识提取链，已就绪材料直接返回，避免重复入库。"""
    with get_connection() as db:
        record = db.execute(
            "SELECT status,trace FROM learning_materials WHERE resource_id=?",
            (resource_id,),
        ).fetchone()
    if record is None:
        raise KeyError(resource_id)
    if record["status"] == "ready":
        return {"points": points(resource_id), "trace": json.loads(record["trace"])}
    resource = get_resource(resource_id)
    source = resource["content"]
    output, trace = extract_knowledge(resource["title"], source)
    for point in output["points"]:
        if point["evidence"] in source:
            continue
        # PDF 排版可能在单词或句子内部插入空白，匹配后保留原文片段。
        positions = [i for i, char in enumerate(source) if not char.isspace()]
        compact_source = "".join(source[i] for i in positions)
        compact_quote = re.sub(r"\s+", "", point["evidence"])
        index = compact_source.find(compact_quote) if compact_quote else -1
        if index < 0:
            # The Agent may lightly paraphrase a citation. Keep the source resource
            # and its proposed citation instead of rejecting the entire import.
            continue
        point["evidence"] = source[
            positions[index] : positions[index + len(compact_quote) - 1] + 1
        ]
    # 在打开写事务之前解析概念：mastery.resolve_concept 自己开连接，和下面的 BEGIN IMMEDIATE
    # 嵌套会抢同一个 sqlite 文件的锁。多个知识点撞同一个概念名是预期的（跨材料共享掌握度）。
    concept_ids = [mastery.resolve_concept(p["name"]) for p in output["points"]]
    with get_connection() as db:
        # 写锁内复核状态，避免并发提取重复插入知识点。
        db.execute("BEGIN IMMEDIATE")
        status = db.execute(
            "SELECT status FROM learning_materials WHERE resource_id=?", (resource_id,)
        ).fetchone()["status"]
        if status != "ready":
            db.executemany(
                "INSERT INTO knowledge_points(resource_id,name,explanation,evidence,concept_id) VALUES (?,?,?,?,?)",
                [
                    (resource_id, p["name"], p["explanation"], p["evidence"], concept_id)
                    for p, concept_id in zip(output["points"], concept_ids)
                ],
            )
            db.execute(
                "UPDATE learning_materials SET status='ready',trace=? WHERE resource_id=?",
                (json.dumps(trace, ensure_ascii=False), resource_id),
            )
    return {"points": points(resource_id), "trace": trace}


def get_quiz(quiz_id: str, public: bool = True) -> dict:
    """作答前隐藏答案及可能泄题的交接信息；评分后提供完整报告。"""
    with get_connection() as db:
        row = db.execute(
            "SELECT state FROM learning_quizzes WHERE id=?", (quiz_id,)
        ).fetchone()
    if row is None:
        raise KeyError(quiz_id)
    state = json.loads(row["state"])
    if public and state["status"] == "answering":
        for q in state["questions"]:
            q.pop("answer", None)
            q.pop("explanation", None)
            q.pop("adaptation", None)
        state.pop("guidance_used", None)
        state.pop("history_used", None)
        state.pop("trace", None)  # Tool results contain the generated answer key.
    return state


def learning_histories(
    resource_id: int, knowledge_ids: set[int], exclude_quiz_id: str | None = None
) -> dict[int, dict]:
    """复用轮次记录构建只读经历；无 graded_at 的旧记录仅以创建时间近似排序。"""
    histories = {
        kid: {"knowledge_id": kid, "recent_attempts": []} for kid in knowledge_ids
    }
    with get_connection() as db:
        rows = db.execute(
            "SELECT id,state,created_at FROM learning_quizzes WHERE resource_id=?",
            (resource_id,),
        ).fetchall()
    records = [
        (json.loads(row["state"]), row["created_at"])
        for row in rows
        if row["id"] != exclude_quiz_id
    ]
    records.sort(
        key=lambda item: (item[0].get("graded_at") or item[1], item[0]["id"]),
        reverse=True,
    )
    for state, created_at in records:
        if state["status"] != "graded":
            continue
        grades = {g["question_id"]: g for g in state["report"]["grades"]}
        for question in state["questions"]:
            kid = question["knowledge_id"]
            if kid not in histories or len(histories[kid]["recent_attempts"]) >= 5:
                continue
            grade = grades[question["id"]]
            histories[kid]["recent_attempts"].append(
                {
                    "quiz_id": state["id"],
                    "question_id": question["id"],
                    "graded_at": state.get("graded_at"),
                    "created_at": created_at,
                    "time_basis": "graded_at"
                    if state.get("graded_at")
                    else "created_at_approximation",
                    "question": question["prompt"],
                    "options": question.get("options", []),
                    "reference_answer": question["answer"],
                    "user_answer": state["answers"][question["id"]],
                    "correct": grade["correct"],
                    "feedback": grade["feedback"],
                    "guidance": grade.get("guidance"),
                    "adaptation": question.get("adaptation", ""),
                    "tested_guidance_from": state.get("guidance_used", {}).get(
                        str(kid)
                    ),
                }
            )
    return histories


def create_quiz(resource_id: int, count: int) -> dict:
    """加权无放回抽样后调用练习 Agent，持久化题目与建议来源快照。"""
    knowledge = points(resource_id)
    if not knowledge:
        raise LearningError("请先提取材料知识点")
    pool = list(knowledge)
    selected = []
    for _ in range(min(count, len(pool))):
        item = random.choices(pool, weights=[p["weight"] for p in pool], k=1)[0]
        selected.append(item)
        pool.remove(item)
    ids = {p["id"] for p in selected}
    histories = learning_histories(resource_id, ids)
    history = []
    with get_connection() as db:
        rows = db.execute(
            "SELECT state FROM learning_quizzes WHERE resource_id=? ORDER BY created_at DESC LIMIT 10",
            (resource_id,),
        ).fetchall()
    for row in rows:
        history.extend(
            {"knowledge_id": q["knowledge_id"], "prompt": q["prompt"]}
            for q in json.loads(row["state"])["questions"]
            if q["knowledge_id"] in ids
        )
    output, trace = run_agent(
        "quiz",
        quiz_tools(selected, history[:20], histories),
        QuizDraft,
        f"请为 sample_knowledge 的每个知识点各出一道题，共 {len(selected)} 道。",
        history_ids=ids,
    )
    generated = output["questions"]
    if len(generated) != len(selected) or {q["knowledge_id"] for q in generated} != ids:
        raise LearningError("出题结果未准确覆盖本轮知识点")
    for question in generated:
        question["id"] = uuid4().hex
        point = next(p for p in selected if p["id"] == question["knowledge_id"])
        if (
            point["practice_guidance"] or histories[point["id"]]["recent_attempts"]
        ) and not question.get("adaptation", "").strip():
            raise LearningError("出题未说明如何回应评估建议")
    state = {
        "id": uuid4().hex,
        "resource_id": resource_id,
        "status": "answering",
        "questions": generated,
        "selected_knowledge": [
            {"id": p["id"], "name": p["name"], "weight": p["weight"]} for p in selected
        ],
        "guidance_used": {
            str(p["id"]): p["practice_guidance"]
            for p in selected
            if p["practice_guidance"]
        },
        "trace": trace,
        "history_used": {str(k): v for k, v in histories.items()},
    }
    with get_connection() as db:
        db.execute(
            "INSERT INTO learning_quizzes VALUES (?,?,?,?)",
            (state["id"], resource_id, json.dumps(state, ensure_ascii=False), now()),
        )
    return get_quiz(state["id"])


def submit(quiz_id: str, answers: dict[str, str]) -> dict:
    """AI 评分完成后，原子保存报告、统计与下一轮建议；重复提交不计数。"""
    state = get_quiz(quiz_id, public=False)
    if state["status"] == "graded":
        return state
    if set(answers) != {q["id"] for q in state["questions"]} or any(
        not a.strip() or len(a) > 2000 for a in answers.values()
    ):
        raise LearningError("请完整回答本轮题目，每题最多 2000 字符")
    knowledge = points(state["resource_id"])
    ids = {q["knowledge_id"] for q in state["questions"]}
    histories = learning_histories(state["resource_id"], ids, exclude_quiz_id=quiz_id)
    output, trace = run_agent(
        "assessment",
        assessment_tools(
            state["questions"],
            answers,
            [p for p in knowledge if p["id"] in ids],
            histories,
        ),
        Report,
        "请读取当前答卷，逐题判分并生成报告。",
        history_ids=ids,
    )
    grades = output["grades"]
    for grade in grades:
        grade["guidance"] = None
        if not grade["correct"]:
            guidance = {key: grade.get(key, "").strip() for key in GUIDANCE_FIELDS}
            if not all(guidance.values()):
                raise LearningError("错题评分缺少完整的下一轮练习建议")
            grade["guidance"] = guidance
    if len(grades) != len(state["questions"]) or {
        g["question_id"] for g in grades
    } != set(answers):
        raise LearningError("评分结果未准确覆盖全部题目")
    state.update(
        status="graded",
        answers=answers,
        report=output,
        correct_count=sum(g["correct"] for g in grades),
        trace=state["trace"] + trace,
        assessment_history_used={str(k): v for k, v in histories.items()},
    )
    mapping = {q["id"]: q["knowledge_id"] for q in state["questions"]}
    with get_connection() as db:
        db.execute("BEGIN IMMEDIATE")
        current = json.loads(
            db.execute(
                "SELECT state FROM learning_quizzes WHERE id=?", (quiz_id,)
            ).fetchone()["state"]
        )
        if current["status"] == "graded":
            return current
        state["graded_at"] = now()
        for g in grades:
            kid = mapping[g["question_id"]]
            if g.get("guidance") and not g["correct"]:
                db.execute(
                    "INSERT OR REPLACE INTO learning_guidance VALUES (?,?,?,?,?)",
                    (
                        kid,
                        quiz_id,
                        g["question_id"],
                        json.dumps(g["guidance"], ensure_ascii=False),
                        now(),
                    ),
                )
            elif g["correct"]:
                db.execute("DELETE FROM learning_guidance WHERE knowledge_id=?", (kid,))
            point = db.execute(
                "SELECT concept_id FROM knowledge_points WHERE id=?",
                (mapping[g["question_id"]],),
            ).fetchone()
            # 掌握度统一记在 concept_mastery（见 services/mastery.py），传入同一个 db 连接，
            # 和上面的建议增删、下面的 quiz 状态更新在同一个事务里原子提交。
            mastery.record_attempt(point["concept_id"], g["correct"], connection=db)
        db.execute(
            "UPDATE learning_quizzes SET state=? WHERE id=?",
            (json.dumps(state, ensure_ascii=False), quiz_id),
        )
    return state

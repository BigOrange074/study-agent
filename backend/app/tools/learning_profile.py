"""画像 Agent 的只读查询工具，来源引用只登记实际返回给模型的数据。"""

import json
from typing import Literal

from langchain_core.tools import tool
from pydantic import Field
from typing_extensions import Annotated

from app.db import get_connection

PageSize = Annotated[int, Field(ge=1, le=30)]
Offset = Annotated[int, Field(ge=0)]


def build_profile_tools():
    evidence: dict[str, dict] = {}
    calls: list[dict] = []
    references: dict[str, str] = {}

    def record(name: str, arguments: dict, items: list[dict]):
        calls.append(
            {"tool": name, "arguments": arguments, "returned_count": len(items)}
        )
        for item in items:
            source_ref = item["ref"]
            if source_ref not in references:
                references[source_ref] = f"E{len(references) + 1}"
            item["source_ref"] = source_ref
            item["ref"] = references[source_ref]
            evidence[item["ref"]] = item

    def page(name, arguments, items, limit, offset):
        selected = items[offset : offset + limit]
        record(name, arguments, selected)
        return {
            "items": selected,
            "total": len(items),
            "offset": offset,
            "has_more": offset + len(selected) < len(items),
        }

    def matches(item, keywords):
        text = json.dumps(item, ensure_ascii=False).casefold()
        return not keywords or any(
            word.strip().casefold() in text for word in keywords if word.strip()
        )

    @tool
    def get_user_overview() -> dict:
        """聚合当前用户的真实数据库概况：上传材料、知识点、已评分练习、计划及活动数量，含当前计划。无用户总览表，不包含模拟用户画像。默认整体画像时可先用它发现数据范围，再分页查询具体来源。"""
        with get_connection() as db:
            totals = {
                name: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for name, table in (
                    ("materials", "learning_materials"),
                    ("knowledge_points", "knowledge_points"),
                    ("plans", "study_plans"),
                    ("notes", "study_plan_notes"),
                    ("messages", "study_plan_messages"),
                )
            }
            totals["graded_quizzes"] = db.execute(
                "SELECT COUNT(*) FROM learning_quizzes WHERE json_extract(state,'$.status')='graded'"
            ).fetchone()[0]
            totals["graded_questions"] = db.execute(
                "SELECT COALESCE(SUM(json_array_length(state,'$.questions')),0) FROM learning_quizzes WHERE json_extract(state,'$.status')='graded'"
            ).fetchone()[0]
            active = db.execute(
                "SELECT id,goal,summary FROM study_plans WHERE status='active' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        result = {
            "ref": "overview",
            "counts": totals,
            "active_plan": dict(active) if active else None,
        }
        record("get_user_overview", {}, [result])
        return result

    @tool
    def search_learning_content(
        keywords: list[str] = [], limit: PageSize = 15, offset: Offset = 0
    ) -> dict:
        """按关键词（或自行扩展的中英文词、缩写、近义词）检索上传材料与知识点，任一词匹配即命中。空列表列出全部，分页返回总数和 has_more。返回匹配字段、短摘要和供详情查询的 kind/id。"""
        with get_connection() as db:
            materials = db.execute(
                "SELECT r.id,r.title,r.content,m.status FROM resources r JOIN learning_materials m ON r.id=m.resource_id ORDER BY r.id DESC"
            ).fetchall()
            points = db.execute(
                "SELECT id,resource_id,name,explanation,evidence FROM knowledge_points ORDER BY id DESC"
            ).fetchall()
        items = []
        for row in materials:
            full = dict(row)
            if matches(full, keywords):
                fields = [
                    key
                    for key in ("title", "content")
                    if matches({key: full[key]}, keywords)
                ]
                items.append(
                    {
                        "ref": f"material:{row['id']}",
                        "kind": "material",
                        "id": row["id"],
                        "title": row["title"],
                        "status": row["status"],
                        "summary": (row["content"] or "")[:500],
                        "matched_fields": fields,
                    }
                )
        for row in points:
            if matches(dict(row), keywords):
                items.append(
                    {"ref": f"knowledge:{row['id']}", "kind": "knowledge", **dict(row)}
                )
        return page(
            "search_learning_content",
            {"keywords": keywords, "limit": limit, "offset": offset},
            items,
            limit,
            offset,
        )

    @tool
    def read_learning_content(
        kind: Literal["material", "knowledge"],
        item_id: int,
        offset: Offset = 0,
        length: Annotated[int, Field(ge=1, le=6000)] = 3000,
    ) -> dict:
        """读取已发现材料的正文片段或知识点详情。material 按字符 offset/length 分页，返回 has_more；knowledge 返回解释、引用和统计。不存在时返回 found=false。"""
        with get_connection() as db:
            if kind == "material":
                row = db.execute(
                    "SELECT r.id,r.title,r.content FROM resources r JOIN learning_materials m ON r.id=m.resource_id WHERE r.id=?",
                    (item_id,),
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT * FROM knowledge_points WHERE id=?", (item_id,)
                ).fetchone()
        if row is None:
            record("read_learning_content", {"kind": kind, "item_id": item_id}, [])
            return {"found": False}
        item = dict(row)
        if kind == "material":
            content = item.pop("content") or ""
            item.update(
                text=content[offset : offset + length],
                offset=offset,
                total_characters=len(content),
                has_more=offset + length < len(content),
            )
        item["ref"] = (
            f"{kind}:{item_id}" if kind == "material" else f"knowledge:{item_id}"
        )
        record(
            "read_learning_content",
            {"kind": kind, "item_id": item_id, "offset": offset, "length": length},
            [item],
        )
        return {"found": True, **item}

    @tool
    def get_practice_history(
        knowledge_ids: list[int] = [],
        keywords: list[str] = [],
        limit: PageSize = 15,
        offset: Offset = 0,
    ) -> dict:
        """查询已评分的实际作答，支持知识点 ID 或关键词过滤，两种条件同时填写时取交集。空条件查询全体。返回题目/选项、用户及参考答案、模型反馈、误解假设和建议来源。旧记录无评分时间时明确标记，模型反馈仅为历史判断。"""
        with get_connection() as db:
            rows = db.execute(
                "SELECT id,state,created_at FROM learning_quizzes WHERE json_extract(state,'$.status')='graded'"
            ).fetchall()
            points = {
                r["id"]: dict(r)
                for r in db.execute("SELECT id,name,resource_id FROM knowledge_points")
            }
        items = []
        for row in rows:
            state = json.loads(row["state"])
            grades = {g["question_id"]: g for g in state["report"]["grades"]}
            for question in state["questions"]:
                kid = question["knowledge_id"]
                if knowledge_ids and kid not in knowledge_ids:
                    continue
                grade = grades[question["id"]]
                item = {
                    "ref": f"attempt:{row['id']}:{question['id']}",
                    "quiz_id": row["id"],
                    "question_id": question["id"],
                    "knowledge_id": kid,
                    "knowledge_name": points.get(kid, {}).get("name"),
                    "resource_id": state["resource_id"],
                    "question": question["prompt"],
                    "options": question.get("options", []),
                    "reference_answer": question["answer"],
                    "user_answer": state["answers"][question["id"]],
                    "correct": grade["correct"],
                    "feedback": grade["feedback"],
                    "guidance": grade.get("guidance"),
                    "tested_guidance_from": state.get("guidance_used", {}).get(
                        str(kid)
                    ),
                    "recorded_at": state.get("graded_at") or row["created_at"],
                    "time_basis": "graded_at"
                    if state.get("graded_at")
                    else "created_at_approximation",
                }
                if matches(item, keywords):
                    items.append(item)
        items.sort(key=lambda item: (item["recorded_at"], item["ref"]), reverse=True)
        result = page(
            "get_practice_history",
            {
                "knowledge_ids": knowledge_ids,
                "keywords": keywords,
                "limit": limit,
                "offset": offset,
            },
            items,
            limit,
            offset,
        )
        result["unit"] = "question_attempt"
        result["matching_quiz_count"] = len({item["quiz_id"] for item in items})
        return result

    @tool
    def get_plan_and_activity_history(
        keywords: list[str] = [], limit: PageSize = 15, offset: Offset = 0
    ) -> dict:
        """查询真实保存的计划目标、步骤完成/用时、辅导对话和笔记。关键词匹配记录及其所属计划目标，空列表浏览全部。各类记录有来源 ref，辅导回复属于模型判断，用户消息属于用户自述。"""
        items = []
        with get_connection() as db:
            plans = {r["id"]: dict(r) for r in db.execute("SELECT * FROM study_plans")}
            items.extend(
                {"ref": f"plan:{p['id']}", "kind": "plan", **p} for p in plans.values()
            )
            for kind, table in (
                ("step", "study_plan_steps"),
                ("note", "study_plan_notes"),
                ("message", "study_plan_messages"),
            ):
                for row in db.execute(f"SELECT * FROM {table} ORDER BY id DESC"):
                    item = {
                        "ref": f"{kind}:{row['id']}",
                        "kind": kind,
                        **dict(row),
                        "plan_goal": plans[row["plan_id"]]["goal"],
                    }
                    items.append(item)
        items = [item for item in items if matches(item, keywords)]
        items.sort(
            key=lambda item: (
                item.get("created_at") or item.get("completed_at") or "",
                item["ref"],
            ),
            reverse=True,
        )
        return page(
            "get_plan_and_activity_history",
            {"keywords": keywords, "limit": limit, "offset": offset},
            items,
            limit,
            offset,
        )

    return (
        [
            get_user_overview,
            search_learning_content,
            read_learning_content,
            get_practice_history,
            get_plan_and_activity_history,
        ],
        evidence,
        calls,
    )

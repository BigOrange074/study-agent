"""学习工作台的编排：把 onboarding 生成的 LearningPlan 存成"生效计划"并随时间追踪。

支持多条计划同时生效（status='active'，见 models/study_plan.py）：adopt_plan() 不会
归档已有的计划，用户可以在「学习规划」里随时再生成一份新的，旧计划不受影响，数量不设
上限。list_active_plans() 列出所有生效计划的摘要（支持置顶排序、删除，见下方
pin_plan()/delete_plan()）；get_plan_view(plan_id) 读单个计划的完整视图；
get_today_overview() 跨所有生效计划合并"今日安排"（产品决策：默认合并展示，不是只看
某一个计划——这意味着没有"切换唯一 active 计划"这个操作，置顶只影响列表排序）。
get_active_plan_view() 保留作为不传 plan_id 时的兼容包装（取"最近创建的一条"），只给
老代码/老测试用，新代码一律传 plan_id。
"""
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from app.agents.progress import tool_call
from app.agents.workbench import TutorAgent
from app.db import get_connection
from app.schemas.onboarding import LearningPlan, PlanStep, ResourceOption
from app.schemas.study_plan import (
    ActivePlanView,
    ChatMessage,
    DayFocus,
    PersistedStep,
    PlanNote,
    PlanSummary,
    TodayStepItem,
    TutorTurn,
)
from app.services import resources as resource_service

_WEEKDAY_LABELS = ["一", "二", "三", "四", "五", "六", "日"]  # date.weekday(): 0=周一


class StudyPlanError(ValueError):
    """当前没有生效的学习计划，或者引用了不存在的步骤。"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> date:
    return datetime.now(timezone.utc).date()


def schedule_steps(steps: list[PlanStep]) -> dict[int, str]:
    """按 depends_on 的拓扑层级（Kahn 算法），把步骤顺次排到今天起的连续日期上：
    无依赖的步骤排今天，依赖步骤排在"它所有依赖里最晚那个"的下一天。纯函数，不碰数据库，
    不解析"每周 3 小时"这类自然语言时间预算。

    对 GoalPlannerAgent 可能给出的异常输入（引用不存在的 step id、循环依赖）保持健壮：
    缺失的依赖直接从依赖列表里丢弃、不参与计算；循环依赖里的步骤拓扑排序永远轮不到、
    排不出层级，循环结束后统一兜底为"视为无依赖"，不会死循环或崩溃。
    """
    by_id = {step.id: step for step in steps}
    # 只保留指向"存在的、非自身"的依赖；引用了不存在的 step id 直接丢弃，不计入该步骤的层级。
    deps = {step.id: [d for d in step.depends_on if d != step.id and d in by_id] for step in steps}
    indegree = {step_id: len(d) for step_id, d in deps.items()}
    dependents: dict[int, list[int]] = {step_id: [] for step_id in by_id}
    for step_id, dep_ids in deps.items():
        for d in dep_ids:
            dependents[d].append(step_id)

    layers: dict[int, int] = {}
    queue = [step_id for step_id, degree in indegree.items() if degree == 0]
    for step_id in queue:
        layers[step_id] = 0
    i = 0
    while i < len(queue):
        step_id = queue[i]
        i += 1
        for nxt in dependents[step_id]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                layers[nxt] = 1 + max(layers[d] for d in deps[nxt])
                queue.append(nxt)
    for step_id in by_id:
        layers.setdefault(step_id, 0)  # 卡在循环依赖里、拓扑排序轮不到的步骤：兜底当无依赖处理

    today = _today()
    return {step_id: (today + timedelta(days=layer)).isoformat() for step_id, layer in layers.items()}


def adopt_plan(normalized_goal: str, plan: LearningPlan, options_by_id: dict[str, ResourceOption]) -> int:
    """把新计划存成一条生效计划。多计划并行：不归档任何已有的 active 计划，用户可以
    同时推进多份计划。返回新计划 id。"""
    dates = schedule_steps(plan.steps)
    with get_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO study_plans (goal, summary, status, created_at) VALUES (?, ?, 'active', ?)",
            (normalized_goal, plan.summary, _now()),
        )
        plan_id = cursor.lastrowid
        for step in plan.steps:
            option = options_by_id.get(step.resource_ref) if step.resource_ref else None
            # ResourceOption 没有单独的 "summary" 字段，reason 就是模型结合用户情况写的
            # 分析文字，内容上最接近；key_points 原样保留。两者是节点检测轨道 B（没有原文
            # 可用时）唯一能依据的素材，之前落库时被丢弃，现在存起来。
            resource_row = resource_service.get_resource_by_url(option.url) if option else None
            resource_id = resource_row["id"] if resource_row else None
            connection.execute(
                """INSERT INTO study_plan_steps
                   (plan_id, step_no, description, depends_on, resource_id, resource_title, resource_url,
                    resource_type, resource_summary, resource_key_points, estimated_minutes, scheduled_date, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'todo')""",
                (
                    plan_id, step.id, step.description, json.dumps(step.depends_on),
                    resource_id,
                    option.title if option else None, option.url if option else None,
                    option.type if option else None,
                    option.reason if option else None,
                    json.dumps(option.key_points, ensure_ascii=False) if option else "[]",
                    step.estimated_minutes, dates.get(step.id),
                ),
            )
        return plan_id


def _row_to_step(row: sqlite3.Row) -> PersistedStep:
    return PersistedStep(
        id=row["id"], plan_id=row["plan_id"], step_no=row["step_no"], description=row["description"],
        depends_on=json.loads(row["depends_on"]), resource_id=row["resource_id"],
        resource_title=row["resource_title"], resource_url=row["resource_url"], resource_type=row["resource_type"],
        resource_summary=row["resource_summary"], resource_key_points=json.loads(row["resource_key_points"]),
        estimated_minutes=row["estimated_minutes"], scheduled_date=row["scheduled_date"],
        status=row["status"], completed_at=row["completed_at"], actual_minutes=row["actual_minutes"],
        inserted_reason=row["inserted_reason"],
    )


def pin_plan(plan_id: int, pinned: bool) -> None:
    """置顶只影响 list_active_plans() 的排序，不改变"是否生效"——多计划并行下每条摘要
    本身就是一条当前生效的计划，没有"切换唯一 active 计划"这个操作。"""
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = _require_plan_row(connection, plan_id)
        # 重复置顶保持原排序，不把时间戳刷新到现在。
        timestamp = (row["pinned_at"] or _now()) if pinned else None
        connection.execute("UPDATE study_plans SET pinned_at = ? WHERE id = ?", (timestamp, plan_id))


def delete_plan(plan_id: int) -> None:
    """永久删除这条计划（外键级联删除它的步骤/笔记/聊天记录）。多计划并行下不需要
    "挑一条顶上成为新 active"——其余计划本来就各自独立生效，不受影响。"""
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        _require_plan_row(connection, plan_id)
        connection.execute("DELETE FROM study_plans WHERE id = ?", (plan_id,))


def _active_plan_row(connection) -> sqlite3.Row | None:
    """兼容包装专用：取"最近创建的一条 active 计划"。多计划场景下新代码应该用
    list_active_plans() / get_plan_view(plan_id)，不要依赖"唯一一条"的假设。"""
    return connection.execute(
        "SELECT * FROM study_plans WHERE status = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()


def _plan_row(connection, plan_id: int) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM study_plans WHERE id = ? AND status = 'active'", (plan_id,)
    ).fetchone()


def _require_plan_row(connection, plan_id: int) -> sqlite3.Row:
    row = _plan_row(connection, plan_id)
    if row is None:
        raise StudyPlanError(f"计划不存在或已归档: {plan_id}")
    return row


def _week_focus(steps: list[PersistedStep], today) -> list[DayFocus]:
    minutes_by_date: dict[str, int] = {}
    for step in steps:
        if step.status != "done" or not step.completed_at:
            continue
        day = step.completed_at[:10]  # completed_at 是 UTC isoformat 时间戳，取日期部分分桶
        minutes_by_date[day] = minutes_by_date.get(day, 0) + (step.actual_minutes or step.estimated_minutes or 0)
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    return [
        DayFocus(
            date=d.isoformat(), label=_WEEKDAY_LABELS[d.weekday()],
            minutes=minutes_by_date.get(d.isoformat(), 0), is_today=(d == today),
        )
        for d in days
    ]


def get_plan_view(plan_id: int) -> ActivePlanView:
    """按 id 查询单个计划的完整视图；plan_id 对应的计划不存在或已归档则抛 StudyPlanError
    （API 层接成 404）。多计划场景下，查看某一条计划的完整时间线走这个函数。"""
    with get_connection() as connection:
        plan_row = _require_plan_row(connection, plan_id)
        plan_id = plan_row["id"]
        steps = [
            _row_to_step(r)
            for r in connection.execute(
                "SELECT * FROM study_plan_steps WHERE plan_id = ? ORDER BY step_no", (plan_id,)
            ).fetchall()
        ]
        notes = [
            PlanNote(id=r["id"], tag=r["tag"], text=r["text"], created_at=r["created_at"])
            for r in connection.execute(
                "SELECT * FROM study_plan_notes WHERE plan_id = ? ORDER BY id DESC", (plan_id,)
            ).fetchall()
        ]
    today = _today()
    today_str = today.isoformat()
    today_tasks = [s for s in steps if s.status != "done" and s.scheduled_date and s.scheduled_date <= today_str]
    completed = [s for s in steps if s.status == "done"]
    total = len(steps)
    return ActivePlanView(
        id=plan_id, goal=plan_row["goal"], summary=plan_row["summary"], created_at=plan_row["created_at"],
        pinned=plan_row["pinned_at"] is not None,
        steps=steps, today_tasks=today_tasks, notes=notes, week_focus=_week_focus(completed, today),
        completed_count=len(completed), total_count=total,
        overall_percent=round(len(completed) / total * 100) if total else 0,
    )


def get_active_plan_view() -> ActivePlanView | None:
    """兼容包装：不传 plan_id 时返回"最近创建的一条生效计划"的视图，没有生效计划则返回
    None（前端用于判断是否展示空态引导）。多计划场景下的新前端代码应改用
    list_active_plans()/get_plan_view(plan_id)，这里只服务旧调用点和过渡期测试。"""
    with get_connection() as connection:
        plan_row = _active_plan_row(connection)
    if plan_row is None:
        return None
    return get_plan_view(plan_row["id"])


def list_active_plans() -> list[PlanSummary]:
    """所有生效计划的摘要，供侧栏计划列表使用。数量不设上限：用户要不要再生成新计划、
    要不要删掉旧计划，完全由自己决定。置顶的排最前（按置顶时间倒序），其余按创建时间
    倒序，和 PlanSummary.pinned 字段配合渲染。"""
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT p.id, p.goal, p.summary, p.created_at, p.pinned_at,
                   COUNT(s.id) AS total_count,
                   SUM(CASE WHEN s.status = 'done' THEN 1 ELSE 0 END) AS completed_count
            FROM study_plans p LEFT JOIN study_plan_steps s ON s.plan_id = p.id
            WHERE p.status = 'active'
            GROUP BY p.id
            ORDER BY p.pinned_at IS NOT NULL DESC, p.pinned_at DESC, p.id DESC
        """).fetchall()
    return [
        PlanSummary(
            id=r["id"], goal=r["goal"], summary=r["summary"], created_at=r["created_at"],
            pinned=r["pinned_at"] is not None, completed_count=r["completed_count"] or 0,
            total_count=r["total_count"] or 0,
            overall_percent=round(r["completed_count"] / r["total_count"] * 100) if r["total_count"] else 0,
        )
        for r in rows
    ]


def get_today_overview() -> list[TodayStepItem]:
    """跨所有生效计划合并"今日安排"（产品决策：默认合并展示，不是只看某一个计划）：
    取每个计划里 scheduled_date 不晚于今天的步骤（含已完成的，前端据此划线展示，和单计划
    视图里 today_tasks 排除已完成不同），每条标注来源计划的目标文案，供前端渲染小标签。"""
    today_str = _today().isoformat()
    with get_connection() as connection:
        plan_rows = connection.execute(
            "SELECT id, goal FROM study_plans WHERE status = 'active'"
        ).fetchall()
        items = []
        for plan_row in plan_rows:
            rows = connection.execute(
                "SELECT * FROM study_plan_steps WHERE plan_id = ? AND scheduled_date IS NOT NULL "
                "AND scheduled_date <= ? ORDER BY step_no",
                (plan_row["id"], today_str),
            ).fetchall()
            for r in rows:
                step = _row_to_step(r)
                items.append(TodayStepItem(**step.model_dump(), plan_goal=plan_row["goal"]))
    items.sort(key=lambda s: (s.scheduled_date or "", s.plan_id, s.step_no))
    return items


def _get_step_row(connection, step_id: int) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM study_plan_steps WHERE id = ?", (step_id,)).fetchone()
    if row is None:
        raise StudyPlanError(f"步骤不存在: {step_id}")
    return row


def get_step(step_id: int) -> PersistedStep:
    with get_connection() as connection:
        return _row_to_step(_get_step_row(connection, step_id))


def insert_remedial_step(plan_id: int, after_step_id: int, description: str, reason: str) -> PersistedStep:
    """在 after_step_id 之后插入一条新步骤：依赖它、排在它的下一天。只被
    services/step_check.py 在节点检测没通过时调用——不触碰其它步骤的日期和依赖关系，
    新步骤是依赖 after_step 的一条平行插入，plan 里原本依赖 after_step 的后续步骤
    保持不变（不会被改成依赖这条新插入的步骤），所以完成这条补救步骤不是推进主线的前提。"""
    with get_connection() as connection:
        after_row = _get_step_row(connection, after_step_id)
        max_step_no = connection.execute(
            "SELECT MAX(step_no) AS m FROM study_plan_steps WHERE plan_id = ?", (plan_id,)
        ).fetchone()["m"]
        new_step_no = (max_step_no or 0) + 1
        new_date = (
            (date.fromisoformat(after_row["scheduled_date"]) + timedelta(days=1)).isoformat()
            if after_row["scheduled_date"] else None
        )
        cursor = connection.execute(
            """INSERT INTO study_plan_steps
               (plan_id, step_no, description, depends_on, estimated_minutes, scheduled_date, status, inserted_reason)
               VALUES (?, ?, ?, ?, ?, ?, 'todo', ?)""",
            (plan_id, new_step_no, description, json.dumps([after_row["step_no"]]), 20, new_date, reason),
        )
        return _row_to_step(
            connection.execute("SELECT * FROM study_plan_steps WHERE id = ?", (cursor.lastrowid,)).fetchone()
        )


def complete_step(step_id: int, actual_minutes: int | None = None) -> PersistedStep:
    with get_connection() as connection:
        row = _get_step_row(connection, step_id)
        minutes = actual_minutes if actual_minutes is not None else row["estimated_minutes"]
        connection.execute(
            "UPDATE study_plan_steps SET status = 'done', completed_at = ?, actual_minutes = ? WHERE id = ?",
            (_now(), minutes, step_id),
        )
        return _row_to_step(connection.execute("SELECT * FROM study_plan_steps WHERE id = ?", (step_id,)).fetchone())


def reopen_step(step_id: int) -> PersistedStep:
    with get_connection() as connection:
        _get_step_row(connection, step_id)
        connection.execute(
            "UPDATE study_plan_steps SET status = 'todo', completed_at = NULL, actual_minutes = NULL WHERE id = ?",
            (step_id,),
        )
        return _row_to_step(connection.execute("SELECT * FROM study_plan_steps WHERE id = ?", (step_id,)).fetchone())


def _build_tutor_context(plan_row: sqlite3.Row, steps: list[PersistedStep]) -> str:
    completed = sum(1 for s in steps if s.status == "done")
    current = next((s for s in steps if s.status != "done"), None)
    lines = [
        f"学习目标：{plan_row['goal']}",
        f"计划摘要：{plan_row['summary']}",
        f"整体进度：{completed} / {len(steps)} 步已完成",
        f"当前正在做的步骤：{current.description if current else '（全部步骤已完成）'}",
    ]
    if current and current.resource_title:
        lines.append(f"这一步关联的资源：《{current.resource_title}》（{current.resource_url}）")
    return "\n".join(lines)


def list_tutor_messages(plan_id: int) -> list[ChatMessage]:
    """按 plan_id 隔离的聊天记录：多计划并行时每条计划各自有一份辅导对话，不共享。"""
    with get_connection() as connection:
        _require_plan_row(connection, plan_id)
        rows = connection.execute(
            "SELECT role, text, created_at FROM study_plan_messages WHERE plan_id = ? ORDER BY id",
            (plan_id,),
        ).fetchall()
    return [ChatMessage(role=r["role"], text=r["text"], created_at=r["created_at"]) for r in rows]


def send_tutor_message(plan_id: int, text: str) -> TutorTurn:
    with get_connection() as connection:
        plan_row = _require_plan_row(connection, plan_id)
        history_rows = connection.execute(
            "SELECT role, text FROM study_plan_messages WHERE plan_id = ? ORDER BY id DESC LIMIT 12",
            (plan_id,),
        ).fetchall()
        history = [{"role": r["role"], "text": r["text"]} for r in reversed(history_rows)]
        steps = [
            _row_to_step(r)
            for r in connection.execute(
                "SELECT * FROM study_plan_steps WHERE plan_id = ? ORDER BY step_no", (plan_id,)
            ).fetchall()
        ]

    context = _build_tutor_context(plan_row, steps)
    with tool_call("tutor", "TutorAgent · 辅导答疑", detail=text[:80]) as call:
        turn = TutorAgent().reply(context, history, text)  # 慢的网络调用放在 DB 连接之外，不占着锁等
        call.result = "已记一笔：" + turn.note if turn.note.strip() else "已回复"

    with get_connection() as connection:
        now = _now()
        connection.execute(
            "INSERT INTO study_plan_messages (plan_id, role, text, created_at) VALUES (?, 'user', ?, ?)",
            (plan_id, text, now),
        )
        connection.execute(
            "INSERT INTO study_plan_messages (plan_id, role, text, created_at) VALUES (?, 'assistant', ?, ?)",
            (plan_id, turn.reply, _now()),
        )
        if turn.note.strip():
            connection.execute(
                "INSERT INTO study_plan_notes (plan_id, tag, text, created_at) VALUES (?, NULL, ?, ?)",
                (plan_id, turn.note.strip(), _now()),
            )
    return turn

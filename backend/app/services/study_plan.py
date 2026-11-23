"""学习工作台的编排：把 onboarding 生成的 LearningPlan 存成"当前生效计划"并随时间追踪。

同一时间只有一条 status='active' 的计划（见 models/study_plan.py）；onboarding 的
OnboardingService.select() 生成计划后会调用这里的 adopt_plan()，工作台首页只读
get_active_plan_view() 这一条；历史计划可切换、置顶和删除，不碰 onboarding 的会话状态。
"""
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from app.agents.progress import tool_call
from app.agents.workbench import TutorAgent
from app.db import get_connection
from app.schemas.onboarding import LearningPlan, PlanStep, ResourceOption
from app.schemas.study_plan import ActivePlanView, ChatMessage, DayFocus, PersistedStep, PlanNote, PlanSummary, TutorTurn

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
    """归档旧的 active 计划（保留历史，不删除），把新计划存成当前生效计划。返回新计划 id。"""
    dates = schedule_steps(plan.steps)
    with get_connection() as connection:
        connection.execute("UPDATE study_plans SET status = 'archived' WHERE status = 'active'")
        cursor = connection.execute(
            "INSERT INTO study_plans (goal, summary, status, created_at) VALUES (?, ?, 'active', ?)",
            (normalized_goal, plan.summary, _now()),
        )
        plan_id = cursor.lastrowid
        for step in plan.steps:
            option = options_by_id.get(step.resource_ref) if step.resource_ref else None
            connection.execute(
                """INSERT INTO study_plan_steps
                   (plan_id, step_no, description, depends_on, resource_title, resource_url,
                    resource_type, estimated_minutes, scheduled_date, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'todo')""",
                (
                    plan_id, step.id, step.description, json.dumps(step.depends_on),
                    option.title if option else None, option.url if option else None,
                    option.type if option else None, step.estimated_minutes, dates.get(step.id),
                ),
            )
        return plan_id


def _row_to_step(row: sqlite3.Row) -> PersistedStep:
    return PersistedStep(
        id=row["id"], step_no=row["step_no"], description=row["description"],
        depends_on=json.loads(row["depends_on"]), resource_title=row["resource_title"],
        resource_url=row["resource_url"], resource_type=row["resource_type"],
        estimated_minutes=row["estimated_minutes"], scheduled_date=row["scheduled_date"],
        status=row["status"], completed_at=row["completed_at"], actual_minutes=row["actual_minutes"],
    )


def list_plans() -> list[PlanSummary]:
    """Pinned plans first (latest pin first), then newest plans; selection is independent."""
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT p.id, p.goal, p.status, p.pinned_at, COUNT(s.id) AS total_count,
                   SUM(CASE WHEN s.status = 'done' THEN 1 ELSE 0 END) AS completed_count
            FROM study_plans p LEFT JOIN study_plan_steps s ON s.plan_id = p.id
            GROUP BY p.id
            ORDER BY p.pinned_at IS NOT NULL DESC, p.pinned_at DESC, p.id DESC
        """).fetchall()
    return [PlanSummary(
        id=r["id"], goal=r["goal"], status=r["status"], pinned=r["pinned_at"] is not None,
        completed_count=r["completed_count"], total_count=r["total_count"],
        overall_percent=round(r["completed_count"] / r["total_count"] * 100) if r["total_count"] else 0,
    ) for r in rows]


def _require_plan(connection, plan_id: int) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM study_plans WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        raise StudyPlanError(f"计划不存在: {plan_id}")
    return row


def pin_plan(plan_id: int, pinned: bool) -> None:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = _require_plan(connection, plan_id)
        # Repeated requests preserve ordering instead of updating the timestamp.
        timestamp = (row["pinned_at"] or _now()) if pinned else None
        connection.execute("UPDATE study_plans SET pinned_at = ? WHERE id = ?", (timestamp, plan_id))


def activate_plan(plan_id: int) -> None:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        _require_plan(connection, plan_id)
        connection.execute("UPDATE study_plans SET status = 'archived' WHERE status = 'active'")
        connection.execute("UPDATE study_plans SET status = 'active' WHERE id = ?", (plan_id,))


def delete_plan(plan_id: int) -> None:
    """Delete child records via foreign keys; choose the first remaining plan if active."""
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = _require_plan(connection, plan_id)
        connection.execute("DELETE FROM study_plans WHERE id = ?", (plan_id,))
        if row["status"] == "active":
            next_plan = connection.execute("""SELECT id FROM study_plans
                ORDER BY pinned_at IS NOT NULL DESC, pinned_at DESC, id DESC LIMIT 1""").fetchone()
            if next_plan:
                connection.execute("UPDATE study_plans SET status = 'active' WHERE id = ?", (next_plan["id"],))


def _active_plan_row(connection) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM study_plans WHERE status = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()


def _require_active_plan_row(connection) -> sqlite3.Row:
    row = _active_plan_row(connection)
    if row is None:
        raise StudyPlanError("当前没有生效的学习计划，请先在「学习规划」里生成一份")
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


def get_active_plan_view() -> ActivePlanView | None:
    with get_connection() as connection:
        plan_row = _active_plan_row(connection)
        if plan_row is None:
            return None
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


def _get_step_row(connection, step_id: int) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM study_plan_steps WHERE id = ?", (step_id,)).fetchone()
    if row is None:
        raise StudyPlanError(f"步骤不存在: {step_id}")
    return row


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


def list_tutor_messages() -> list[ChatMessage]:
    with get_connection() as connection:
        plan_row = _require_active_plan_row(connection)
        rows = connection.execute(
            "SELECT role, text, created_at FROM study_plan_messages WHERE plan_id = ? ORDER BY id",
            (plan_row["id"],),
        ).fetchall()
    return [ChatMessage(role=r["role"], text=r["text"], created_at=r["created_at"]) for r in rows]


def send_tutor_message(text: str) -> TutorTurn:
    with get_connection() as connection:
        plan_row = _require_active_plan_row(connection)
        plan_id = plan_row["id"]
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

"""跨来源统一的掌握度服务：learning.py（材料练习）和 step_check.py（study_plan 节点检测）
都通过这里读写 concepts / concept_mastery 表，掌握度的公式只在这里实现一份。

权重/连对的更新规则是从 services/learning.py 原来内联在 submit() 里的逻辑原样搬过来的，
行为不变：答对且连对达到 2 次才降权重，答错直接 +2；weight 夹在 [1, 10] 之间。

每个函数都接受一个可选的 connection：调用方如果已经在一个写事务里（比如 learning.submit()
要把掌握度更新和题目状态、建议一起原子提交），传入自己的 connection 直接复用，不开嵌套事务；
不传时各自开一个独立的事务（供不需要和别的写操作绑在一起的调用方，比如将来的管理端点）。
sqlite3 对同一个文件只允许一个写事务，两个 get_connection() 各自 BEGIN IMMEDIATE 会互相
等锁甚至死锁，所以不能在已经持有事务的地方再调用"会自己开事务"的版本。
"""
import re
import sqlite3
from datetime import datetime, timezone

from app.db import get_connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize(name: str) -> str:
    """trim + 合并内部空白。去重只按这个归一化后的名称做大小写不敏感精确匹配，
    不做语义/向量相似度匹配——这是明确的简化，见 models/concept.py 的说明。"""
    return re.sub(r"\s+", " ", name.strip())


def _resolve_concept(connection: sqlite3.Connection, name: str) -> int:
    normalized = _normalize(name)
    if not normalized:
        raise ValueError("概念名称不能为空")
    connection.execute(
        "INSERT OR IGNORE INTO concepts (name, created_at) VALUES (?, ?)", (normalized, _now())
    )
    row = connection.execute(
        "SELECT id FROM concepts WHERE name = ? COLLATE NOCASE", (normalized,)
    ).fetchone()
    concept_id = row["id"]
    connection.execute("INSERT OR IGNORE INTO concept_mastery (concept_id) VALUES (?)", (concept_id,))
    return concept_id


def resolve_concept(name: str, connection: sqlite3.Connection | None = None) -> int:
    """按归一化名称找到或创建一个概念，并确保对应的 concept_mastery 行存在（默认值）。"""
    if connection is not None:
        return _resolve_concept(connection, name)
    with get_connection() as new_connection:
        return _resolve_concept(new_connection, name)


def get_mastery(concept_id: int) -> dict:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM concept_mastery WHERE concept_id = ?", (concept_id,)
        ).fetchone()
    if row is None:
        raise ValueError(f"概念不存在或还没有掌握度记录: {concept_id}")
    return dict(row)


def _record_attempt(connection: sqlite3.Connection, concept_id: int, correct: bool) -> dict:
    row = connection.execute(
        "SELECT * FROM concept_mastery WHERE concept_id = ?", (concept_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"概念不存在或还没有掌握度记录: {concept_id}")
    streak = row["streak"] + 1 if correct else 0
    weight = (
        max(1, row["weight"] - (1 if streak >= 2 else 0)) if correct else min(10, row["weight"] + 2)
    )
    connection.execute(
        """UPDATE concept_mastery SET
           attempts = attempts + 1, errors = errors + ?, streak = ?, weight = ?, last_practiced = ?
           WHERE concept_id = ?""",
        (int(not correct), streak, weight, _now(), concept_id),
    )
    return dict(
        connection.execute("SELECT * FROM concept_mastery WHERE concept_id = ?", (concept_id,)).fetchone()
    )


def record_attempt(concept_id: int, correct: bool, connection: sqlite3.Connection | None = None) -> dict:
    """记一次作答，更新 attempts/errors/streak/weight，返回更新后的掌握度行。
    这是全局唯一一处写 concept_mastery 的地方：材料练习和 study_plan 节点检测都调用这里，
    保证同一个概念不管从哪条路径练习，掌握度状态都是同一份、同一套公式。"""
    if connection is not None:
        return _record_attempt(connection, concept_id, correct)
    with get_connection() as new_connection:
        new_connection.execute("BEGIN IMMEDIATE")
        return _record_attempt(new_connection, concept_id, correct)

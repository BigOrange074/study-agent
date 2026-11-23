"""onboarding 会话（追问/推荐阶段的中间状态）的持久化表。

取代 services/onboarding.py 之前进程内存里的 _SESSIONS 字典：重启服务、甚至以后要加
"节点检测没过，回头重新 onboarding 一次"这类联动时，都不会因为内存态丢失而断掉。
每条会话对应一次从目标到学习计划的完整流程，字段和 services/onboarding.py 的
_Session dataclass 一一对应。
"""

ONBOARDING_SCHEMA = """
CREATE TABLE IF NOT EXISTS onboarding_sessions (
    id TEXT PRIMARY KEY,
    raw_goal TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'clarifying' CHECK (stage IN ('clarifying', 'selecting', 'done')),
    qa_history TEXT NOT NULL DEFAULT '[]',
    pending_questions TEXT NOT NULL DEFAULT '[]',
    clarify_rounds INTEGER NOT NULL DEFAULT 0,
    normalized_goal TEXT NOT NULL DEFAULT '',
    recommendation TEXT,
    plan TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

"""把 onboarding 生成的 LearningPlan 持久化下来、随时间追踪完成情况的表。

onboarding 的 ClarifierAgent/RecommenderAgent/GoalPlannerAgent 只负责"产出一份计划"，
会话状态也只存在进程内存里（services/onboarding.py 的 _SESSIONS），重启即丢。
这里新增的三张表是另一层：同一时间只有一条 status='active' 的 study_plans 记录，
工作台（/ 首页）读的就是这条 active 计划 + 它的步骤完成情况，不是 onboarding 的会话。

resource_title/resource_url/resource_type 是从 ResourceOption 冗余快照进来的：
ResourceOption.option_id 形如 "yt-xxx"，和 resources 表的自增主键对不上，不强行建外键。
"""

STUDY_PLAN_SCHEMA = """
CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    pinned_at TEXT
);

CREATE TABLE IF NOT EXISTS study_plan_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    step_no INTEGER NOT NULL,
    description TEXT NOT NULL,
    depends_on TEXT NOT NULL DEFAULT '[]',
    resource_title TEXT,
    resource_url TEXT,
    resource_type TEXT,
    estimated_minutes INTEGER,
    scheduled_date TEXT,
    status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'done')),
    completed_at TEXT,
    actual_minutes INTEGER
);
CREATE INDEX IF NOT EXISTS idx_study_plan_steps_plan ON study_plan_steps(plan_id);

CREATE TABLE IF NOT EXISTS study_plan_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    tag TEXT,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_study_plan_notes_plan ON study_plan_notes(plan_id);

CREATE TABLE IF NOT EXISTS study_plan_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_study_plan_messages_plan ON study_plan_messages(plan_id);
"""

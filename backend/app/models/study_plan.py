"""把 onboarding 生成的 LearningPlan 持久化下来、随时间追踪完成情况的表。

onboarding 的 ClarifierAgent/RecommenderAgent/GoalPlannerAgent 只负责"产出一份计划"，
会话状态也只存在进程内存里（services/onboarding.py 的 _SESSIONS），重启即丢。
这里新增的三张表是另一层：study_plans 支持多条 status='active' 的记录同时存在
（见 services/study_plan.py，adopt_plan() 不会归档旧计划），工作台（/ 首页）读的是
所有 active 计划 + 它们各自的步骤完成情况，不是 onboarding 的会话，数量不设上限。

resource_title/resource_url/resource_type/resource_summary/resource_key_points 是从
ResourceOption 冗余快照进来的：ResourceOption.option_id 形如 "yt-xxx"，和 resources 表的
自增主键对不上，不强行建外键；resource_id 则是尽力解析出的 resources 表主键（能解析到
就填，解析不到就是 NULL），节点检测（见 services/step_check.py）靠它判断"这一步关联的资源
是不是已入库、可提取知识点的上传材料"。resource_summary/resource_key_points 本来
RecommenderAgent 就生成好了，之前落库时被丢弃，现在存起来供节点检测的轨道 B（没有原文可用
时，依据这两个字段出题）使用。inserted_reason 非空时说明这一步是因为什么被自动插入的
补救步骤——是节点检测没通过时自动生成的，不是用户自己加的。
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
    resource_id INTEGER REFERENCES resources(id),
    resource_title TEXT,
    resource_url TEXT,
    resource_type TEXT,
    resource_summary TEXT,
    resource_key_points TEXT NOT NULL DEFAULT '[]',
    estimated_minutes INTEGER,
    scheduled_date TEXT,
    status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'done')),
    completed_at TEXT,
    actual_minutes INTEGER,
    inserted_reason TEXT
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

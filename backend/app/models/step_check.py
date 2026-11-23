"""study_plan 节点检测（完成一个步骤后的掌握度检查）的持久化表。

每条记录对应"针对某个 study_plan_steps 行发起的一次检测"。track='material' 时完全复用
材料练习的流水线（services/learning.py 的 create_quiz/get_quiz/submit），quiz_ref 存
learning_quizzes.id，这张表只是一个指针 + 审计记录，不重复存题目；track='concept' 时没有
预先存在的知识点可以引用，quiz_ref 为空，state 自己存完整的题目/作答/报告 JSON（和
learning_quizzes.state 同样的 blob 思路）。
"""

STEP_CHECK_SCHEMA = """
CREATE TABLE IF NOT EXISTS study_plan_checks (
    id TEXT PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
    step_id INTEGER NOT NULL REFERENCES study_plan_steps(id) ON DELETE CASCADE,
    track TEXT NOT NULL CHECK (track IN ('material', 'concept')),
    quiz_ref TEXT,
    state TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_study_plan_checks_step ON study_plan_checks(step_id);
"""

LEARNING_SCHEMA = """
CREATE TABLE IF NOT EXISTS learning_materials (
    resource_id INTEGER PRIMARY KEY REFERENCES resources(id) ON DELETE CASCADE,
    filename TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
    trace TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS knowledge_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    name TEXT NOT NULL, explanation TEXT NOT NULL, evidence TEXT NOT NULL,
    -- 掌握度（attempts/errors/streak/weight）不再存在这张表里，统一记在 concept_mastery
    -- （见 models/concept.py）：材料练习和 study_plan 节点检测共用同一份掌握度，不是两份。
    concept_id INTEGER NOT NULL REFERENCES concepts(id)
);
CREATE TABLE IF NOT EXISTS learning_quizzes (
    id TEXT PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    state TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learning_guidance (
    knowledge_id INTEGER PRIMARY KEY REFERENCES knowledge_points(id) ON DELETE CASCADE,
    source_quiz_id TEXT NOT NULL REFERENCES learning_quizzes(id) ON DELETE CASCADE,
    source_question_id TEXT NOT NULL,
    guidance TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

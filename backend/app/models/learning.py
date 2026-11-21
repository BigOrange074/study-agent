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
    attempts INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0, weight INTEGER NOT NULL DEFAULT 3,
    last_practiced TEXT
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

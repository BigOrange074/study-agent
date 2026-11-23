"""跨来源统一的知识点/概念表：材料练习（knowledge_points）和 study_plan 的节点检测
都把掌握度状态记在这里，而不是各自维护一份自己的 attempts/errors/streak/weight。

去重只按归一化后的名称精确/大小写不敏感匹配（见 services/mastery.py 的 resolve_concept），
不做语义/向量相似度匹配——这是一个明确的简化，"Dijkstra 不能处理负权边"和"Dijkstra 算法的
负权边局限"不会被识别成同一个概念。简单、确定性、可审计，比引入 embedding 匹配更符合这个
项目一直坚持的"AI 不决定流程，流程是写死的规则"的风格；后续如果需要更智能的合并，再单独升级。
"""

CONCEPT_SCHEMA = """
CREATE TABLE IF NOT EXISTS concepts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS concept_mastery (
    concept_id INTEGER PRIMARY KEY REFERENCES concepts(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    weight INTEGER NOT NULL DEFAULT 3,
    last_practiced TEXT
);
"""

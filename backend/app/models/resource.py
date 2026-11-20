RESOURCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_id TEXT,
    resource_type TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    title TEXT,
    author TEXT,
    description TEXT,
    content TEXT,
    metadata TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata) AND json_type(metadata) = 'object'),
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    summary TEXT,
    summarized_at TEXT,
    UNIQUE (source, source_id)
);
"""

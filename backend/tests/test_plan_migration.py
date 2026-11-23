import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.db import init_database


class PlanMigrationTests(unittest.TestCase):
    def test_existing_plans_survive_repeated_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with closing(sqlite3.connect(path)) as connection, connection:
                connection.execute("""CREATE TABLE study_plans (
                    id INTEGER PRIMARY KEY, goal TEXT, summary TEXT, status TEXT, created_at TEXT
                )""")
                connection.execute("INSERT INTO study_plans VALUES (1,'旧目标','旧摘要','active','2026-11-23')")
            init_database(path)
            init_database(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT goal,pinned_at FROM study_plans").fetchall(),
                                 [("旧目标", None)])

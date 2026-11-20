import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import BACKEND_DIR, get_database_path
from app.db import get_connection
from app.main import app


class FoundationTests(unittest.TestCase):
    def test_relative_database_path(self):
        with patch.dict(os.environ, {"DATABASE_PATH": "data/test.db"}):
            self.assertEqual(get_database_path(), BACKEND_DIR / "data/test.db")

    def test_database_persistence_rollback_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "test.db"
            with get_connection(path) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
                connection.execute("INSERT INTO sample (name) VALUES (?)", ("学习计划",))
            with get_connection(path) as connection:
                self.assertEqual(connection.execute("SELECT name FROM sample").fetchone()["name"], "学习计划")
            with self.assertRaises(ValueError):
                with get_connection(path) as connection:
                    connection.execute("INSERT INTO sample (name) VALUES (?)", ("rollback",))
                    raise ValueError("abort")
            with get_connection(path) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM sample").fetchone()[0], 1)

    def test_api_and_static_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app.db"
            with patch.dict(os.environ, {"DATABASE_PATH": str(path)}):
                with TestClient(app) as client:
                    self.assertTrue(path.exists())
                    self.assertEqual(client.get("/api/health").json(), {"status": "ok", "database": "ok"})
                    response = client.get("/")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("AI 学习助手 · 学习工作台", response.text)
                    for asset in ("css/style.css", "js/main.js", "js/api.js"):
                        self.assertEqual(client.get("/static/" + asset).status_code, 200)
                    with patch("app.api.health.get_connection", side_effect=sqlite3.OperationalError("unavailable")):
                        self.assertEqual(client.get("/api/health").status_code, 503)


if __name__ == "__main__":
    unittest.main()

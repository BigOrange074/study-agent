import os
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from app.db import get_connection, init_database
from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.services import resources as crud
from app.tools import resources as tools


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "resources.db")})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        init_database()
        init_database()

    def create(self, **kwargs):
        data = {"source": "bilibili", "resource_type": "video", "url": "https://example.com/1", "content": "正文", "summary": "摘要"}
        data.update(kwargs)
        return crud.create_resource(ResourceCreate(**data))

    def test_crud_json_pagination_and_nullable_fields(self):
        resource = self.create(metadata={"tags": ["学习"], "duration_seconds": 120})
        self.assertEqual(crud.get_resource(resource["id"]), resource)
        self.assertEqual(resource["metadata"]["tags"], ["学习"])
        second = self.create(url="https://example.com/2", source="web", resource_type="article")
        self.assertEqual(crud.list_resources(limit=1)[0]["id"], second["id"])
        self.assertEqual(crud.list_resources(offset=1)[0]["id"], resource["id"])
        self.assertEqual(len(crud.list_resources(source="web", resource_type="article")), 1)
        updated = crud.update_resource(resource["id"], ResourceUpdate(title="标题", author=None))
        self.assertEqual(updated["content"], "正文")
        self.assertEqual(updated["summary"], "摘要")
        self.assertIsNone(updated["author"])
        self.assertTrue(crud.delete_resource(resource["id"]))
        self.assertFalse(crud.delete_resource(resource["id"]))
        self.assertIsNone(crud.get_resource(resource["id"]))
        self.assertIsNone(crud.update_resource(resource["id"], ResourceUpdate(title="missing")))

    def test_unique_constraints_and_rollback(self):
        first = self.create(source_id="BV1")
        with self.assertRaises(crud.ResourceConflictError):
            self.create()
        with self.assertRaises(crud.ResourceConflictError):
            self.create(url="https://example.com/2", source_id="BV1")
        second = self.create(url="https://example.com/3")
        with self.assertRaises(crud.ResourceConflictError):
            crud.update_resource(second["id"], ResourceUpdate(url=first["url"]))
        self.assertEqual(crud.get_resource(second["id"])["url"], second["url"])
        self.create(url="https://example.com/4")
        self.assertEqual(len(crud.list_resources()), 3)

    def test_summary_invalidation(self):
        resource = self.create()
        rid = resource["id"]
        unchanged = crud.update_resource(rid, ResourceUpdate(content="正文", metadata={"likes": 2}))
        self.assertEqual(unchanged["summarized_at"], resource["summarized_at"])
        cleared = crud.update_resource(rid, ResourceUpdate(content="新正文"))
        self.assertIsNone(cleared["summary"])
        self.assertIsNone(cleared["summarized_at"])
        refreshed = crud.update_resource(rid, ResourceUpdate(content="第三版", summary="新摘要"))
        self.assertEqual(refreshed["summary"], "新摘要")
        self.assertIsNotNone(refreshed["summarized_at"])
        cleared = crud.update_resource(rid, ResourceUpdate(summary=None, content=None))
        self.assertIsNone(cleared["summary"])
        self.assertEqual(cleared["created_at"], resource["created_at"])

    def test_validation_and_database_json_constraint(self):
        for field in ["source", "resource_type", "url", "metadata", "fetched_at"]:
            with self.subTest(field=field), self.assertRaises(ValidationError):
                ResourceUpdate(**{field: None})
        with self.assertRaises(ValidationError):
            ResourceCreate(source="web", resource_type="post", url="x", published_at="2026-01-01T00:00:00")
        resource = self.create(published_at="2026-01-01T08:00:00+08:00")
        self.assertEqual(datetime.fromisoformat(resource["published_at"]).hour, 0)
        with self.assertRaises(ValueError):
            crud.list_resources(limit=101)
        with self.assertRaises(sqlite3.IntegrityError):
            with get_connection() as connection:
                connection.execute("UPDATE resources SET metadata = '[]'")
        self.assertEqual(crud.get_resource(resource["id"])["metadata"], {})

    def test_langchain_tools(self):
        result = tools.create_resource.invoke({"data": {"source": "web", "resource_type": "article", "url": "https://example.com/tool", "metadata": {"tags": ["中文"]}}})
        self.assertTrue(result["ok"], result)
        rid = result["data"]["id"]
        self.assertEqual(tools.get_resource.invoke({"resource_id": rid})["data"]["metadata"]["tags"], ["中文"])
        self.assertEqual(len(tools.list_resources.invoke({"source": "web"})["data"]), 1)
        updated = tools.update_resource.invoke({"resource_id": rid, "changes": {"title": "工具更新"}})
        self.assertEqual(updated["data"]["title"], "工具更新")
        duplicate = tools.create_resource.invoke({"data": {"source": "web", "resource_type": "article", "url": "https://example.com/tool"}})
        self.assertEqual(duplicate["error"]["code"], "conflict")
        self.assertEqual(tools.list_resources.invoke({"limit": 0})["error"]["code"], "invalid_input")
        self.assertIsInstance(tools.create_resource.invoke({"data": {"source": "web"}}), str)
        self.assertTrue(tools.delete_resource.invoke({"resource_id": rid})["data"])
        self.assertFalse(tools.delete_resource.invoke({"resource_id": rid})["data"])
        self.assertIsNone(tools.get_resource.invoke({"resource_id": rid})["data"])


if __name__ == "__main__":
    unittest.main()

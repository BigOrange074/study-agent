import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.llm import LLMError
from app.db import init_database
from app.main import app
from app.schemas.learning_profile import ProfileInference
from app.services.learning import upload
from app.services.learning_profile import build_profile
from app.tools.learning_profile import build_profile_tools
from fastapi.testclient import TestClient


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ, {"DATABASE_PATH": str(Path(self.temp.name) / "profile.db")}
        )
        self.env.start()
        init_database()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_tools_overview_search_details_and_no_data(self):
        resource = upload("planning.md", "Replanning 根据执行反馈调整计划。".encode())
        tools, evidence, calls = build_profile_tools()
        by_name = {t.name: t for t in tools}
        self.assertEqual(len(tools), 5)
        self.assertEqual(
            by_name["get_user_overview"].invoke({})["counts"]["materials"], 1
        )
        found = by_name["search_learning_content"].invoke(
            {"keywords": ["replanning"], "limit": 1}
        )
        self.assertEqual(found["total"], 1)
        self.assertEqual(
            by_name["search_learning_content"].invoke({"keywords": ["biology"]})[
                "total"
            ],
            0,
        )
        detail = by_name["read_learning_content"].invoke(
            {"kind": "material", "item_id": resource["id"], "length": 5}
        )
        self.assertTrue(detail["has_more"])
        self.assertEqual(by_name["get_practice_history"].invoke({})["total"], 0)
        self.assertEqual(
            by_name["get_plan_and_activity_history"].invoke({})["total"], 0
        )
        self.assertIn(
            f"material:{resource['id']}",
            [item["source_ref"] for item in evidence.values()],
        )
        self.assertEqual(len(calls), 6)

    def test_query_normalization_and_invalid_citations(self):
        def inference(query, tools, model=None):
            self.assertEqual(query, ["planning"])
            tools[0].invoke({})
            return ProfileInference(
                expanded_keywords=["规划"],
                material_summary="暂无材料",
                learning_context="暂无记录",
                findings=[],
                planning_considerations=[],
                missing_information=["缺少练习"],
            )

        with patch(
            "app.services.learning_profile.infer_profile", side_effect=inference
        ):
            result = build_profile([" planning ", "planning", ""])
        self.assertEqual(result.mode, "focused")
        self.assertEqual(result.sources_consulted, [])
        invalid = ProfileInference(
            expanded_keywords=[],
            material_summary="",
            learning_context="",
            findings=[
                {
                    "topic": "x",
                    "assessment": "x",
                    "reasoning_summary": "x",
                    "evidence_refs": ["invented"],
                    "uncertainty": "",
                }
            ],
            planning_considerations=[],
            missing_information=[],
        )

        def bad(query, tools, model=None):
            tools[0].invoke({})
            return invalid

        with patch("app.services.learning_profile.infer_profile", side_effect=bad):
            with self.assertRaises(LLMError):
                build_profile()

    def test_api_default_string_list_and_validation(self):
        def inference(query, tools, model=None):
            tools[0].invoke({})
            return ProfileInference(
                expanded_keywords=[],
                material_summary="",
                learning_context="暂无学习记录",
                findings=[],
                planning_considerations=[],
                missing_information=["没有记录"],
            )

        with (
            patch("app.services.learning_profile.infer_profile", side_effect=inference),
            TestClient(app) as client,
        ):
            for body in ({}, {"query": "规划"}, {"query": ["规划", "工具"]}):
                response = client.post("/api/learning-profile", json=body)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("tool_calls", response.json())
                self.assertNotIn("evidence", response.json())
                self.assertEqual(
                    response.json()["mode"], "overall" if not body else "focused"
                )
            self.assertEqual(client.post("/api/learning-profile").status_code, 200)
            detailed = client.post(
                "/api/learning-profile", json={"include_details": True}
            )
            self.assertEqual(detailed.status_code, 200)
            self.assertIn("tool_calls", detailed.json())
            self.assertIn("evidence", detailed.json())
            self.assertEqual(
                client.post("/api/learning-profile", json={"query": 123}).status_code,
                422,
            )

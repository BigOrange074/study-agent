import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents import LLMClient, LLMError, MockLLM, make_llm
from app.config import load_env_file
from app.main import app
from app.schemas.planning import Step
from app.services.planning import PlanError, PlanningService, topo_sort


class ScriptedLLM(LLMClient):
    """Critic rejects the first round, approves the second."""

    def __init__(self):
        self.reviews = 0

    def complete(self, system, messages, json_mode=False):
        if "[ROLE:planner]" in system:
            return json.dumps({"steps": [{"id": 1, "description": "only step"}]})
        if "[ROLE:critic]" in system:
            self.reviews += 1
            return json.dumps({"approved": self.reviews > 1, "feedback": "再具体一些"})
        return "done"


class TopoSortTests(unittest.TestCase):
    def test_orders_by_dependency(self):
        steps = [Step(id=3, description="c", depends_on=[2]), Step(id=1, description="a"),
                 Step(id=2, description="b", depends_on=[1])]
        self.assertEqual([s.id for s in topo_sort(steps)], [1, 2, 3])

    def test_invalid_plans_raise(self):
        for steps in (
            [Step(id=1, description="a", depends_on=[2]), Step(id=2, description="b", depends_on=[1])],
            [Step(id=1, description="a", depends_on=[9])],
            [Step(id=1, description="a"), Step(id=1, description="b")],
        ):
            with self.assertRaises(PlanError):
                topo_sort(steps)


class PlanningServiceTests(unittest.TestCase):
    def test_mock_run_end_to_end(self):
        result = PlanningService(MockLLM(), provider="mock").run("两周入门 Python")
        self.assertTrue(result.approved)
        self.assertEqual(result.rounds, 1)
        self.assertEqual(sorted(result.results), [1, 2, 3])
        self.assertEqual([e.kind for e in result.events], ["plan", "result", "result", "result", "review"])

    def test_replans_after_rejection(self):
        result = PlanningService(ScriptedLLM(), max_rounds=3).run("goal")
        self.assertTrue(result.approved)
        self.assertEqual(result.rounds, 2)

    def test_make_llm(self):
        self.assertIsInstance(make_llm("mock"), MockLLM)
        with self.assertRaises(LLMError):
            make_llm("unknown")
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
            with self.assertRaises(LLMError):
                make_llm("deepseek")


class EnvFileTests(unittest.TestCase):
    def test_env_file_does_not_override_existing_vars(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("# comment\nX_TEST_A=from_file\nX_TEST_B='quoted' # note\n", encoding="utf-8")
            with patch.dict(os.environ, {"X_TEST_A": "from_env"}):
                load_env_file(path)
                self.assertEqual(os.environ["X_TEST_A"], "from_env")
                self.assertEqual(os.environ["X_TEST_B"], "quoted")
            os.environ.pop("X_TEST_B", None)


class PlanningApiTests(unittest.TestCase):
    def test_planning_endpoint_with_mock(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {"DATABASE_PATH": str(Path(directory) / "app.db"), "LLM_PROVIDER": "mock"}
            with patch.dict(os.environ, env), TestClient(app) as client:
                response = client.post("/api/planning/run", json={"goal": "准备数据结构考试"})
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertTrue(body["approved"])
                self.assertEqual(body["provider"], "mock")
                self.assertEqual(client.post("/api/planning/run", json={"goal": ""}).status_code, 422)

    def test_planning_endpoint_reports_llm_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {"DATABASE_PATH": str(Path(directory) / "app.db"), "LLM_PROVIDER": "deepseek",
                   "DEEPSEEK_API_KEY": ""}
            with patch.dict(os.environ, env), TestClient(app) as client:
                self.assertEqual(client.post("/api/planning/run", json={"goal": "x"}).status_code, 502)


if __name__ == "__main__":
    unittest.main()

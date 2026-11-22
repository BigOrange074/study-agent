import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents.onboarding import ClarifierAgent, GoalPlannerAgent, RecommenderAgent
from app.agents.onboarding.retrieval import search_external_resources, search_user_context
from app.main import app
from app.services.onboarding import OnboardingError, OnboardingService

# backend/.env 里可能配置了真实渠道（deepseek / youtube），这里显式钉死成 mock，保证测试不花钱、不耗配额。
_MOCK_ENV = {"LLM_PROVIDER": "mock", "EXTERNAL_RETRIEVAL_PROVIDER": "mock"}


@patch.dict(os.environ, _MOCK_ENV)
class RetrievalMockTests(unittest.TestCase):
    def test_user_context_search_returns_profile_snippet(self):
        result = search_user_context("学习 Python")
        self.assertEqual(len(result), 1)
        self.assertIn("mock", result[0].source)

    def test_external_search_returns_resources_with_links(self):
        result = search_external_resources("学习 Python")
        self.assertEqual(len(result), 3)
        for item in result:
            self.assertTrue(item.url.startswith("https://"))
            self.assertTrue(item.resource_id)


@patch.dict(os.environ, _MOCK_ENV)
class ClarifierAgentTests(unittest.TestCase):
    def test_asks_when_missing_time_or_level(self):
        check = ClarifierAgent("mock").check("我想学 Python", [])
        self.assertTrue(check.needs_clarification)
        self.assertTrue(check.questions)

    def test_no_clarification_when_detail_present(self):
        check = ClarifierAgent("mock").check("零基础，每周 5 小时，想学 Python 数据分析", [])
        self.assertFalse(check.needs_clarification)

    def test_proceeds_after_answers_given(self):
        qa = [{"question": "基础怎么样？", "answer": "零基础"}]
        check = ClarifierAgent("mock").check("我想学 Python", qa)
        self.assertFalse(check.needs_clarification)
        self.assertIn("零基础", check.normalized_goal)


@patch.dict(os.environ, _MOCK_ENV)
class RecommenderAgentTests(unittest.TestCase):
    def test_recommend_merges_facts_from_retrieval_with_llm_commentary(self):
        result = RecommenderAgent("mock").recommend("零基础学 Python 数据分析", [])
        self.assertTrue(result.options)
        for option in result.options:
            self.assertTrue(option.url.startswith("https://"))
            self.assertTrue(option.key_points)
            self.assertTrue(option.reason)


@patch.dict(os.environ, _MOCK_ENV)
class GoalPlannerAgentTests(unittest.TestCase):
    def test_plan_references_selected_resources(self):
        options = RecommenderAgent("mock").recommend("零基础学 Python", []).options[:2]
        plan = GoalPlannerAgent("mock").plan("零基础学 Python", "summary", options)
        self.assertEqual(plan.selected_options, [o.option_id for o in options])
        refs = {s.resource_ref for s in plan.steps if s.resource_ref}
        self.assertEqual(refs, {o.option_id for o in options})


@patch.dict(os.environ, _MOCK_ENV)
class OnboardingServiceTests(unittest.TestCase):
    def test_full_pipeline_with_clarification_round(self):
        service = OnboardingService("mock")
        start = service.start("我想学 Python")
        self.assertEqual(start.stage, "clarify")
        self.assertTrue(start.questions)

        clarified = service.clarify(start.session_id, ["零基础", "每周 5 小时"])
        self.assertEqual(clarified.stage, "recommend")
        self.assertTrue(clarified.options)

        chosen = [clarified.options[0].option_id]
        result = service.select(start.session_id, chosen)
        self.assertEqual(result.stage, "plan")
        self.assertEqual(result.plan.selected_options, chosen)

    def test_skips_clarification_when_goal_is_detailed(self):
        service = OnboardingService("mock")
        start = service.start("零基础，每周 5 小时，想学 Python 数据分析")
        self.assertEqual(start.stage, "recommend")

    def test_select_rejects_unknown_option(self):
        service = OnboardingService("mock")
        start = service.start("零基础，每周 5 小时，想学 Python")
        with self.assertRaises(OnboardingError):
            service.select(start.session_id, ["not-a-real-id"])

    def test_unknown_session_raises(self):
        with self.assertRaises(OnboardingError):
            OnboardingService("mock").clarify("no-such-session", ["x"])


@patch.dict(os.environ, _MOCK_ENV)
class OnboardingApiTests(unittest.TestCase):
    def test_full_pipeline_through_http(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {"DATABASE_PATH": str(Path(directory) / "app.db"), "LLM_PROVIDER": "mock"}
            with patch.dict(os.environ, env), TestClient(app) as client:
                start = client.post("/api/onboarding/start", json={"goal": "我想学 Python"}).json()
                self.assertEqual(start["stage"], "clarify")

                clarified = client.post(
                    "/api/onboarding/clarify",
                    json={"session_id": start["session_id"], "answers": ["零基础", "每周 5 小时"]},
                ).json()
                self.assertEqual(clarified["stage"], "recommend")
                self.assertTrue(clarified["options"])

                option_id = clarified["options"][0]["option_id"]
                plan_response = client.post(
                    "/api/onboarding/select",
                    json={"session_id": start["session_id"], "option_ids": [option_id]},
                )
                self.assertEqual(plan_response.status_code, 200)
                body = plan_response.json()
                self.assertEqual(body["stage"], "plan")
                self.assertEqual(body["plan"]["selected_options"], [option_id])

                # 生成计划后应自动落地为工作台的「当前生效计划」（study_plan 模块，见 test_study_plan.py）。
                active = client.get("/api/study-plan/active").json()
                self.assertIsNotNone(active)
                self.assertEqual(active["goal"], clarified["normalized_goal"])
                self.assertEqual(active["total_count"], len(body["plan"]["steps"]))

                missing = client.post(
                    "/api/onboarding/clarify", json={"session_id": "nope", "answers": ["x"]}
                )
                self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()

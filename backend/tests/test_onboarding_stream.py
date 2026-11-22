"""流式接口 + 工具调用进度事件 + 追问候选项的测试：全部 mock，不调用真实 API。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents import progress
from app.agents.onboarding import youtube
from app.main import app

_MOCK_ENV = {"LLM_PROVIDER": "mock", "EXTERNAL_RETRIEVAL_PROVIDER": "mock"}


def _events(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


class ProgressTests(unittest.TestCase):
    def tearDown(self):
        progress.subscribe(None)

    def test_no_subscriber_is_noop(self):
        with progress.tool_call("x", "X") as call:
            call.result = "ok"  # 不报错即可

    def test_emits_start_done_and_error(self):
        received = []
        progress.subscribe(received.append)
        with progress.tool_call("a", "A", detail="d") as call:
            call.result = "done!"
        with self.assertRaises(RuntimeError):
            with progress.tool_call("b", "B"):
                raise RuntimeError("boom")
        self.assertEqual([e["status"] for e in received], ["start", "done", "start", "error"])
        self.assertEqual(received[1]["result"], "done!")
        self.assertEqual(received[0]["id"], received[1]["id"])
        self.assertIn("boom", received[3]["result"])


@patch.dict(os.environ, _MOCK_ENV)
class StreamApiTests(unittest.TestCase):
    def test_stream_pipeline_emits_tool_events_and_results(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory) / "app.db")}), TestClient(app) as client:
                start = _events(client.post("/api/onboarding/start/stream", json={"goal": "我想学 Python"}))
                self.assertEqual(start[0]["event"], "tool")
                self.assertEqual(start[0]["tool"], "clarifier")
                result = start[-1]
                self.assertEqual(result["event"], "result")
                self.assertEqual(result["data"]["stage"], "clarify")
                # 每个追问问题都带有可点选的候选答案
                self.assertEqual(len(result["data"]["question_options"]), len(result["data"]["questions"]))
                session_id = result["data"]["session_id"]

                clarified = _events(client.post(
                    "/api/onboarding/clarify/stream", json={"session_id": session_id, "answers": ["零基础", "3 小时"]}
                ))
                tools = [e["tool"] for e in clarified if e["event"] == "tool" and e["status"] == "done"]
                self.assertEqual(tools[:3], ["clarifier", "plan_search", "user_context"])
                self.assertIn("mock_search", tools)
                self.assertEqual(tools[-1], "annotate")
                recommend = clarified[-1]["data"]
                self.assertEqual(recommend["stage"], "recommend")

                option_id = recommend["options"][0]["option_id"]
                planned = _events(client.post(
                    "/api/onboarding/select/stream", json={"session_id": session_id, "option_ids": [option_id]}
                ))
                self.assertIn("goal_planner", [e.get("tool") for e in planned])
                self.assertEqual(planned[-1]["data"]["stage"], "plan")

    def test_stream_reports_errors_as_events(self):
        with TestClient(app) as client:
            events = _events(client.post("/api/onboarding/select/stream", json={"session_id": "nope", "option_ids": ["x"]}))
        self.assertEqual(events, [{"event": "error", "status": 404, "detail": "会话不存在或已过期: nope"}])


class RelevanceMergeTests(unittest.TestCase):
    def test_options_sorted_by_relevance_and_clamped(self):
        from app.agents.onboarding import RecommenderAgent
        from app.schemas.onboarding import AnnotationResult, ExternalResource

        candidates = [
            ExternalResource(resource_id=f"r{i}", title=f"T{i}", type="video", source="YouTube",
                             url=f"https://example.com/{i}", summary="s")
            for i in range(3)
        ]
        annotation = AnnotationResult(user_context_summary="u", annotations=[
            {"resource_id": "r0", "key_points": [], "reason": "", "relevance": 1},
            {"resource_id": "r1", "key_points": [], "reason": "", "relevance": 9},
            {"resource_id": "r2", "key_points": [], "reason": "", "relevance": 4},
            {"resource_id": "ghost", "key_points": [], "reason": "", "relevance": 5},
        ])
        result = RecommenderAgent("mock")._merge("goal", annotation, candidates)
        self.assertEqual([o.option_id for o in result.options], ["r1", "r2", "r0"])
        self.assertEqual(result.options[0].relevance, 5)


class YoutubeUnescapeTests(unittest.TestCase):
    def test_html_entities_are_unescaped(self):
        item = {"id": {"videoId": "v"}, "snippet": {"title": "Rust &amp; Go: It&#39;s fun", "channelTitle": "A&amp;B"}}
        resource = youtube.to_external_resource(item)
        self.assertEqual(resource.title, "Rust & Go: It's fun")
        self.assertIn("A&B", resource.summary)


if __name__ == "__main__":
    unittest.main()

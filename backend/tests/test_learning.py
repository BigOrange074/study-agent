import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import init_database
from app.main import app
from app.services import learning
from app.services.resources import get_resource
from app.tools.learning import assessment_tools, quiz_tools
from fastapi.testclient import TestClient


class LearningTests(unittest.TestCase):
    def test_history_records_grading_order_scope_and_snapshot(self):
        import json

        from app.db import get_connection
        from app.tools.learning import learning_history_tool

        q = self.quiz()
        report = {
            "grades": [
                {"question_id": item["id"], "correct": True, "feedback": "本次正确"}
                for item in q["questions"]
            ],
            "summary": "正确",
            "advice": "继续",
        }
        with patch("app.services.learning.run_agent", return_value=(report, [])):
            saved = learning.submit(
                q["id"], {i["id"]: "return" for i in q["questions"]}
            )
        kid = q["questions"][0]["knowledge_id"]
        self.assertIn("graded_at", saved)
        history = learning.learning_histories(self.resource["id"], {kid})
        self.assertEqual(history[kid]["recent_attempts"][0]["user_answer"], "return")
        self.assertEqual(history[kid]["recent_attempts"][0]["time_basis"], "graded_at")
        self.assertEqual(
            learning.learning_histories(self.resource["id"], {kid}, q["id"])[kid][
                "recent_attempts"
            ],
            [],
        )
        tool = learning_history_tool(history)
        self.assertEqual(tool.invoke({"knowledge_id": kid})["knowledge_id"], kid)
        with self.assertRaises(ValueError):
            tool.invoke({"knowledge_id": 99999})
        with get_connection() as db:
            state = dict(saved)
            state.pop("graded_at")
            db.execute(
                "UPDATE learning_quizzes SET state=? WHERE id=?",
                (json.dumps(state), q["id"]),
            )
        legacy = learning.learning_histories(self.resource["id"], {kid})
        self.assertEqual(
            legacy[kid]["recent_attempts"][0]["time_basis"], "created_at_approximation"
        )
        new = self.quiz()
        self.assertNotIn("history_used", new)
        self.assertEqual(
            len(
                learning.learning_histories(self.resource["id"], {kid})[kid][
                    "recent_attempts"
                ]
            ),
            1,
        )

    def test_extraction_accepts_and_persists_more_than_twenty_points(self):
        from app.schemas.learning import Extraction

        data = {
            "points": [
                {
                    "name": f"知识点{i}",
                    "explanation": "说明",
                    "evidence": "return 返回值。",
                }
                for i in range(30)
            ]
        }
        validated = Extraction.model_validate(data).model_dump()
        with patch(
            "app.services.learning.extract_knowledge", return_value=(validated, [])
        ):
            result = learning.extract(self.resource["id"])
        self.assertEqual(len(result["points"]), 30)
        self.assertEqual(len(learning.points(self.resource["id"])), 30)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ, {"DATABASE_PATH": str(Path(self.temp.name) / "test.db")}
        )
        self.env.start()
        init_database()
        self.client = TestClient(app)
        self.resource = learning.upload(
            "笔记.md", "return 返回值。print 显示输出。".encode()
        )

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def extract(self):
        with patch(
            "app.services.learning.extract_knowledge",
            return_value=(
                {
                    "points": [
                        {
                            "name": "返回值",
                            "explanation": "return 返回值",
                            "evidence": "return 返回值。",
                        },
                        {
                            "name": "输出",
                            "explanation": "print 输出",
                            "evidence": "print 显示输出。",
                        },
                    ]
                },
                [],
            ),
        ):
            return learning.extract(self.resource["id"])["points"]

    def quiz(self):
        points = self.extract()
        data = {
            "questions": [
                {
                    "knowledge_id": p["id"],
                    "kind": "blank",
                    "prompt": p["name"] + "使用 ____",
                    "options": [],
                    "answer": "return",
                    "explanation": p["evidence"],
                    "adaptation": "结合历史表现核实概念",
                }
                for p in points
            ]
        }
        with patch("app.services.learning.run_agent", return_value=(data, [])):
            return learning.create_quiz(self.resource["id"], 2)

    def test_upload_reuses_resource_and_scoped_tool(self):
        listed = learning.materials()
        self.assertEqual(listed[0]["id"], self.resource["id"])
        self.assertEqual(
            self.client.get("/api/learning/files/missing").status_code, 404
        )
        self.assertEqual(
            self.client.post(
                "/api/learning/materials?filename=x.pdf", content=b"x"
            ).status_code,
            422,
        )

    def test_extract_idempotent_and_accepts_agent_citation(self):
        first = self.extract()
        self.assertEqual(self.extract(), first)
        second = learning.upload("other.txt", b"hello")
        with patch(
            "app.services.learning.extract_knowledge",
            return_value=(
                {"points": [{"name": "x", "explanation": "x", "evidence": "invented"}]},
                [],
            ),
        ):
            learning.extract(second["id"])
        self.assertEqual(learning.points(second["id"])[0]["evidence"], "invented")

    def test_ai_grades_all_answers_and_counts_once(self):
        q = self.quiz()
        self.assertNotIn("answer", q["questions"][0])
        self.assertNotIn("trace", q)
        answers = {item["id"]: "anything" for item in q["questions"]}
        report = {
            "grades": [
                {
                    "question_id": item["id"],
                    "correct": False,
                    "feedback": "wrong",
                    "possible_misunderstanding": "可能混淆",
                    "next_check": "核实返回值",
                    "question_suggestion": "用新例子检测",
                }
                for item in q["questions"]
            ],
            "summary": "需复习",
            "advice": "再练",
        }
        with patch(
            "app.services.learning.run_agent", return_value=(report, [])
        ) as agent:
            graded = learning.submit(q["id"], answers)
            self.assertEqual(learning.submit(q["id"], answers), graded)
            self.assertEqual(agent.call_count, 1)
        self.assertEqual(
            [p["weight"] for p in learning.points(self.resource["id"])], [5, 5]
        )
        self.assertEqual(
            [p["errors"] for p in learning.points(self.resource["id"])], [1, 1]
        )
        self.assertEqual(
            self.client.get("/api/learning/quizzes/" + q["id"]).json()["status"],
            "graded",
        )

    def test_bad_grade_does_not_change_stats(self):
        q = self.quiz()
        with patch(
            "app.services.learning.run_agent",
            return_value=({"grades": [], "summary": "x", "advice": "x"}, []),
        ):
            with self.assertRaises(learning.LearningError):
                learning.submit(q["id"], {i["id"]: "x" for i in q["questions"]})
        self.assertEqual(learning.get_quiz(q["id"])["status"], "answering")
        self.assertEqual(learning.points(self.resource["id"])[0]["attempts"], 0)

    def test_streak_reduces_weight(self):
        for _ in range(3):
            q = self.quiz()
            report = {
                "grades": [
                    {"question_id": item["id"], "correct": True, "feedback": "correct"}
                    for item in q["questions"]
                ],
                "summary": "好",
                "advice": "继续",
            }
            with patch("app.services.learning.run_agent", return_value=(report, [])):
                learning.submit(q["id"], {i["id"]: "return" for i in q["questions"]})
        p = learning.points(self.resource["id"])[0]
        self.assertEqual((p["streak"], p["weight"], p["attempts"]), (3, 1, 3))

    def test_tools_and_page(self):
        self.assertEqual(
            [t.name for t in quiz_tools([], [])],
            ["sample_knowledge", "read_question_history"],
        )
        self.assertEqual(assessment_tools([], {}, [])[0].invoke({})["answers"], {})
        self.assertEqual(self.client.get("/learning").status_code, 200)
        self.assertEqual(self.client.get("/static/js/learning.js").status_code, 200)

    def test_guidance_handoff_snapshot_and_clear_on_correct(self):
        q = self.quiz()
        guidance = {
            "possible_misunderstanding": "可能把输出当返回值",
            "next_check": "区分屏幕输出与返回值",
            "question_suggestion": "给一个赋值场景预测变量值",
        }
        report = {
            "grades": [
                {
                    "question_id": item["id"],
                    "correct": False,
                    "feedback": "需核实",
                    **guidance,
                }
                for item in q["questions"]
            ],
            "summary": "待核实",
            "advice": "补练",
        }
        with patch("app.services.learning.run_agent", return_value=(report, [])):
            learning.submit(q["id"], {i["id"]: "print" for i in q["questions"]})
        points = learning.points(self.resource["id"])
        self.assertEqual(points[0]["practice_guidance"]["source_quiz_id"], q["id"])
        data = {
            "questions": [
                {
                    "knowledge_id": p["id"],
                    "kind": "blank",
                    "prompt": "新情境 ____",
                    "options": [],
                    "answer": "return",
                    "explanation": p["evidence"],
                    "adaptation": "用赋值场景验证返回值混淆",
                }
                for p in points
            ]
        }

        def generate(role, tools, schema, instruction, **kwargs):
            self.assertEqual(role, "quiz")
            context = tools[0].invoke({})
            self.assertEqual(
                context[0]["practice_guidance"]["next_check"], guidance["next_check"]
            )
            return data, []

        with patch("app.services.learning.run_agent", side_effect=generate):
            new = learning.create_quiz(self.resource["id"], 2)
        self.assertNotIn("guidance_used", new)
        self.assertNotIn("adaptation", new["questions"][0])
        saved = learning.get_quiz(new["id"], public=False)
        self.assertEqual(
            saved["guidance_used"][str(points[0]["id"])]["source_quiz_id"], q["id"]
        )
        correct = {
            "grades": [
                {
                    "question_id": item["id"],
                    "correct": True,
                    "feedback": "正确",
                    "guidance": None,
                }
                for item in new["questions"]
            ],
            "summary": "本轮正确",
            "advice": "继续",
        }
        with patch("app.services.learning.run_agent", return_value=(correct, [])):
            learning.submit(new["id"], {i["id"]: "return" for i in new["questions"]})
        self.assertIsNone(learning.points(self.resource["id"])[0]["practice_guidance"])
        self.assertTrue(learning.get_quiz(new["id"])["guidance_used"])

    def test_office_upload_download_and_agent_context(self):
        import io
        from zipfile import ZipFile

        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr(
                "word/document.xml", "<document><p><t>函数返回值</t></p></document>"
            )
        raw = data.getvalue()
        response = self.client.post(
            "/api/learning/materials?filename=course.docx", content=raw
        )
        self.assertEqual(response.status_code, 200)
        resource_id = response.json()["id"]
        self.assertEqual(get_resource(resource_id)["content"], "函数返回值")
        resource = get_resource(resource_id)
        downloaded = self.client.get(resource["url"])
        self.assertEqual(downloaded.content, raw)

    def test_missing_guidance_rejects_entire_submission(self):
        quiz = self.quiz()
        report = {
            "grades": [
                {"question_id": q["id"], "correct": False, "feedback": "错误"}
                for q in quiz["questions"]
            ],
            "summary": "需复习",
            "advice": "再练",
        }
        with patch("app.services.learning.run_agent", return_value=(report, [])):
            with self.assertRaisesRegex(learning.LearningError, "缺少完整"):
                learning.submit(quiz["id"], {q["id"]: "x" for q in quiz["questions"]})
        self.assertEqual(learning.get_quiz(quiz["id"])["status"], "answering")
        self.assertTrue(
            all(p["attempts"] == 0 for p in learning.points(self.resource["id"]))
        )

    def test_learning_initialization_preserves_existing_resource(self):
        from app.db import get_connection

        init_database()
        init_database()
        self.assertEqual(get_resource(self.resource["id"])["title"], "笔记.md")
        with get_connection() as db:
            self.assertTrue(db.execute("PRAGMA foreign_keys").fetchone()[0])
        response = self.client.get("/openapi.json")
        paths = response.json()["paths"]
        for path in (
            "/api/health",
            "/api/planning/run",
            "/api/onboarding/start",
            "/api/onboarding/clarify",
            "/api/onboarding/select",
        ):
            self.assertIn(path, paths)


if __name__ == "__main__":
    unittest.main()

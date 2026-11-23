"""study_plan 节点检测（step_check）的测试：轨道判断的三个分支（material/concept/none）、
轨道 B 的 mock 出题/评分、轨道 A 复用材料练习流水线、掌握度确实写进 concept_mastery、
触发补救步骤插入的阈值边界、以及插入的新步骤不影响其它步骤。全部 mock，不调用真实接口。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import init_database
from app.schemas.onboarding import LearningPlan, PlanStep, ResourceOption
from app.schemas.resource import ResourceCreate
from app.services import learning, mastery, step_check
from app.services import resources as resource_service
from app.services import study_plan as study_plan_service
from app.services.step_check import StepCheckError

_MOCK_ENV = {"LLM_PROVIDER": "mock", "EXTERNAL_RETRIEVAL_PROVIDER": "mock"}


@patch.dict(os.environ, _MOCK_ENV)
class StepCheckTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "app.db")})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        init_database()

    # ---- 轨道判断 ----------------------------------------------------------

    def _adopt_plan(self, steps, options_by_id=None):
        plan = LearningPlan(
            goal="学 Rust", selected_options=list((options_by_id or {}).keys()), steps=steps, summary="summary"
        )
        return study_plan_service.adopt_plan("学 Rust", plan, options_by_id or {})

    def test_no_track_when_step_has_no_usable_content(self):
        plan_id = self._adopt_plan([PlanStep(id=1, description="", depends_on=[], estimated_minutes=10)])
        step_id = study_plan_service.get_active_plan_view().steps[0].id
        self.assertIsNone(step_check.start_check(step_id))

    def test_concept_track_when_step_has_description_but_no_ready_material(self):
        option = ResourceOption(
            option_id="yt-1", title="Rust 视频", type="video", source="YouTube",
            url="https://youtube.com/watch?v=1", key_points=["讲所有权"], reason="适合入门",
        )
        plan_id = self._adopt_plan(
            [PlanStep(id=1, description="看视频", depends_on=[], resource_ref="yt-1", estimated_minutes=10)],
            {"yt-1": option},
        )
        step_id = study_plan_service.get_active_plan_view().steps[0].id
        mock_questions = [
            {"concept_name": "所有权", "kind": "blank", "prompt": "所有权是____", "options": [],
             "answer": "唯一绑定", "explanation": "依据简介推断"},
        ]
        with patch("app.services.step_check.run_agent", return_value=({"questions": mock_questions}, [])):
            check = step_check.start_check(step_id)
        self.assertEqual(check.track, "concept")
        self.assertTrue(check.questions)

    def test_material_track_when_resource_is_ready_upload(self):
        # 用 learning.upload() 走完整上传流程（而不是直接 create_resource），这样才会同时
        # 建好 learning_materials 行——_has_ready_material() 判断的正是这张表的 status。
        uploaded = learning.upload("讲义.txt", "第一章：变量。第二章：函数。".encode())
        resource = resource_service.get_resource(uploaded["id"])
        option = ResourceOption(
            option_id="doc-1", title="讲义", type="document", source="upload",
            url=resource["url"], key_points=[], reason="",
        )
        plan_id = self._adopt_plan(
            [PlanStep(id=1, description="读讲义", depends_on=[], resource_ref="doc-1", estimated_minutes=10)],
            {"doc-1": option},
        )
        step_id = study_plan_service.get_active_plan_view().steps[0].id
        # 提取知识点之前，"已就绪的上传材料"这个条件不满足，但步骤本身有描述，
        # 所以会退到轨道 B，而不是完全没有检测。
        with patch("app.services.step_check.run_agent", return_value=(
            {"questions": [{"concept_name": "变量", "kind": "blank", "prompt": "q", "options": [],
                            "answer": "a", "explanation": "e"}]}, [],
        )):
            fallback_check = step_check.start_check(step_id)
        self.assertEqual(fallback_check.track, "concept")

        with patch(
            "app.services.learning.extract_knowledge",
            return_value=({"points": [
                {"name": "变量", "explanation": "变量存值", "evidence": "第一章：变量。"},
                {"name": "函数", "explanation": "函数封装逻辑", "evidence": "第二章：函数。"},
            ]}, []),
        ):
            learning.extract(resource["id"])

        quiz_data = {
            "questions": [
                {"knowledge_id": p["id"], "kind": "blank", "prompt": p["name"] + "是____",
                 "options": [], "answer": "x", "explanation": p["evidence"]}
                for p in learning.points(resource["id"])
            ]
        }
        with patch("app.services.learning.run_agent", return_value=(quiz_data, [])):
            check = step_check.start_check(step_id)
        self.assertEqual(check.track, "material")
        self.assertEqual(len(check.questions), 2)

    # ---- 轨道 B：出题 + 评分 + 掌握度回写 ------------------------------------

    def _start_concept_check(self, questions=None):
        option = ResourceOption(
            option_id="yt-1", title="Rust 视频", type="video", source="YouTube",
            url="https://youtube.com/watch?v=1", key_points=["讲所有权"], reason="适合入门",
        )
        self._adopt_plan(
            [PlanStep(id=1, description="看视频学所有权", depends_on=[], resource_ref="yt-1", estimated_minutes=10)],
            {"yt-1": option},
        )
        step_id = study_plan_service.get_active_plan_view().steps[0].id
        questions = questions or [
            {"concept_name": "所有权", "kind": "blank", "prompt": "所有权是____", "options": [],
             "answer": "唯一绑定", "explanation": "依据简介推断"},
        ]
        with patch("app.services.step_check.run_agent", return_value=({"questions": questions}, [])):
            check = step_check.start_check(step_id)
        return step_id, check

    def test_concept_track_correct_answer_updates_mastery_without_remedial_step(self):
        step_id, check = self._start_concept_check()
        qid = check.questions[0].id
        grade_data = {
            "grades": [{"question_id": qid, "correct": True, "feedback": "正确"}],
            "summary": "掌握得不错",
        }
        with patch("app.services.step_check.run_agent", return_value=(grade_data, [])):
            result = step_check.submit_check(check.id, {qid: "唯一绑定"})
        self.assertEqual(result.grades[0].correct, True)
        self.assertIsNone(result.inserted_step)
        concept_id = mastery.resolve_concept("所有权")
        self.assertEqual(mastery.get_mastery(concept_id)["attempts"], 1)

    def test_concept_track_two_wrong_triggers_remedial_step(self):
        questions = [
            {"concept_name": "所有权", "kind": "blank", "prompt": "q1", "options": [], "answer": "a", "explanation": "e"},
            {"concept_name": "借用", "kind": "blank", "prompt": "q2", "options": [], "answer": "b", "explanation": "e"},
        ]
        step_id, check = self._start_concept_check(questions)
        q1, q2 = check.questions[0].id, check.questions[1].id
        grade_data = {
            "grades": [
                {"question_id": q1, "correct": False, "feedback": "不对",
                 "possible_misunderstanding": "混淆了所有权转移", "next_check": "再测一次所有权",
                 "question_suggestion": "重新看一遍所有权那段并手写一个例子"},
                {"question_id": q2, "correct": False, "feedback": "不对",
                 "possible_misunderstanding": "不理解借用", "next_check": "测试借用",
                 "question_suggestion": "练习借用检查器的报错案例"},
            ],
            "summary": "两题都答错了",
        }
        with patch("app.services.step_check.run_agent", return_value=(grade_data, [])):
            result = step_check.submit_check(check.id, {q1: "x", q2: "y"})
        self.assertIsNotNone(result.inserted_step)
        self.assertIn("所有权", result.inserted_step.reason)
        self.assertEqual(result.inserted_step.step.depends_on, [1])  # 依赖原步骤的 step_no
        # 原计划其它步骤（这里只有一个）日期不受影响；新步骤独立存在
        view = study_plan_service.get_active_plan_view()
        self.assertEqual(view.total_count, 2)

    def test_concept_track_single_wrong_does_not_trigger_remedial_step(self):
        questions = [
            {"concept_name": "所有权", "kind": "blank", "prompt": "q1", "options": [], "answer": "a", "explanation": "e"},
            {"concept_name": "借用", "kind": "blank", "prompt": "q2", "options": [], "answer": "b", "explanation": "e"},
        ]
        step_id, check = self._start_concept_check(questions)
        q1, q2 = check.questions[0].id, check.questions[1].id
        grade_data = {
            "grades": [
                {"question_id": q1, "correct": False, "feedback": "不对",
                 "possible_misunderstanding": "x", "next_check": "x", "question_suggestion": "x"},
                {"question_id": q2, "correct": True, "feedback": "对"},
            ],
            "summary": "一半对",
        }
        with patch("app.services.step_check.run_agent", return_value=(grade_data, [])):
            result = step_check.submit_check(check.id, {q1: "x", q2: "b"})
        self.assertIsNone(result.inserted_step)  # 只错 1 题，不触发（避免单次失手就抖动）

    def test_concept_track_incomplete_answers_raise(self):
        step_id, check = self._start_concept_check()
        qid = check.questions[0].id
        with self.assertRaises(StepCheckError):
            step_check.submit_check(check.id, {})

    def test_concept_track_resubmit_is_idempotent(self):
        step_id, check = self._start_concept_check()
        qid = check.questions[0].id
        grade_data = {"grades": [{"question_id": qid, "correct": True, "feedback": "好"}], "summary": "s"}
        with patch("app.services.step_check.run_agent", return_value=(grade_data, [])):
            first = step_check.submit_check(check.id, {qid: "唯一绑定"})
            second = step_check.submit_check(check.id, {qid: "唯一绑定"})
        self.assertEqual(first.grades[0].correct, second.grades[0].correct)
        concept_id = mastery.resolve_concept("所有权")
        self.assertEqual(mastery.get_mastery(concept_id)["attempts"], 1)  # 重复提交不重复计入


if __name__ == "__main__":
    unittest.main()

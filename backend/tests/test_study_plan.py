"""学习工作台（study_plan）的测试：调度算法、落库聚合、步骤完成/取消、TutorAgent mock 分支、
以及 API 层对「没有生效计划」的 404 处理。全部 mock，不调用真实接口。"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents.workbench import TutorAgent
from app.db import init_database
from app.main import app
from app.schemas.onboarding import LearningPlan, PlanStep, ResourceOption
from app.services import study_plan as service
from app.services.study_plan import StudyPlanError, schedule_steps

_MOCK_ENV = {"LLM_PROVIDER": "mock", "EXTERNAL_RETRIEVAL_PROVIDER": "mock"}


def _step(id, description="step", depends_on=None, resource_ref=None, estimated_minutes=30):
    return PlanStep(
        id=id, description=description, depends_on=depends_on or [], resource_ref=resource_ref,
        estimated_minutes=estimated_minutes,
    )


class ScheduleStepsTests(unittest.TestCase):
    def test_no_dependencies_all_scheduled_today(self):
        today = date.today().isoformat()
        dates = schedule_steps([_step(1), _step(2)])
        self.assertEqual(dates, {1: today, 2: today})

    def test_chain_of_dependencies_spreads_across_days(self):
        today = date.today()
        dates = schedule_steps([_step(1), _step(2, depends_on=[1]), _step(3, depends_on=[2])])
        self.assertEqual(dates[1], today.isoformat())
        self.assertEqual(dates[2], (today + timedelta(days=1)).isoformat())
        self.assertEqual(dates[3], (today + timedelta(days=2)).isoformat())

    def test_step_waits_for_latest_of_multiple_dependencies(self):
        today = date.today()
        dates = schedule_steps([_step(1), _step(2, depends_on=[1]), _step(3), _step(4, depends_on=[2, 3])])
        self.assertEqual(dates[4], (today + timedelta(days=2)).isoformat())  # 跟着更晚的依赖（2），不是 3

    def test_missing_or_cyclic_dependency_falls_back_to_no_dependency(self):
        today = date.today().isoformat()
        # 999 不存在；3 和 4 互相依赖（模型偶尔会出这种错，调度不能因此崩溃或死循环）
        dates = schedule_steps([_step(1, depends_on=[999]), _step(3, depends_on=[4]), _step(4, depends_on=[3])])
        self.assertEqual(dates, {1: today, 3: today, 4: today})


@patch.dict(os.environ, _MOCK_ENV)
class StudyPlanServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "app.db")})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        init_database()

    def _adopt(self, goal="学 Rust", steps=None):
        steps = steps or [
            _step(1, "看入门视频", resource_ref="yt-1", estimated_minutes=40),
            _step(2, "动手写第一个程序", depends_on=[1], estimated_minutes=60),
        ]
        plan = LearningPlan(goal=goal, selected_options=["yt-1"], steps=steps, summary="先看视频再动手")
        option = ResourceOption(
            option_id="yt-1", title="Rust 入门", type="video", source="YouTube",
            url="https://youtube.com/watch?v=1", key_points=[], reason="",
        )
        return service.adopt_plan(goal, plan, {"yt-1": option})

    def test_no_active_plan_returns_none(self):
        self.assertIsNone(service.get_active_plan_view())

    def test_adopt_plan_persists_steps_with_schedule_and_resource_snapshot(self):
        self._adopt()
        view = service.get_active_plan_view()
        self.assertEqual(view.goal, "学 Rust")
        self.assertEqual(view.total_count, 2)
        self.assertEqual(view.completed_count, 0)
        self.assertEqual(view.overall_percent, 0)
        first = next(s for s in view.steps if s.step_no == 1)
        self.assertEqual(first.resource_title, "Rust 入门")
        self.assertEqual(first.scheduled_date, date.today().isoformat())
        # 第一步今天就排了，没有未满足依赖，应该出现在「今日安排」里
        self.assertIn(first.id, [t.id for t in view.today_tasks])
        second = next(s for s in view.steps if s.step_no == 2)
        self.assertNotIn(second.id, [t.id for t in view.today_tasks])  # 依赖第一步，排到了明天

    def test_adopting_new_plan_archives_the_old_one(self):
        self._adopt(goal="学 Rust")
        first_id = service.get_active_plan_view().id
        self._adopt(goal="学 Go")
        view = service.get_active_plan_view()
        self.assertEqual(view.goal, "学 Go")
        self.assertNotEqual(view.id, first_id)

    def test_pin_order_survives_reload_and_does_not_change_active_plan(self):
        first = self._adopt(goal="旧计划")
        second = self._adopt(goal="新计划")
        self.assertEqual([p.id for p in service.list_plans()], [second, first])
        service.pin_plan(first, True)
        init_database()
        self.assertEqual([p.id for p in service.list_plans()], [first, second])
        self.assertTrue(service.list_plans()[0].pinned)
        self.assertEqual(service.get_active_plan_view().id, second)
        service.pin_plan(first, True)
        service.pin_plan(first, False)
        self.assertEqual([p.id for p in service.list_plans()], [second, first])

    def test_switch_restores_each_plans_progress_and_chat(self):
        first = self._adopt(goal="旧计划")
        step = service.get_active_plan_view().steps[0]
        service.complete_step(step.id, 18)
        service.send_tutor_message("旧计划的问题")
        second = self._adopt(goal="新计划")
        self.assertEqual(service.list_tutor_messages(), [])
        service.activate_plan(first)
        self.assertEqual(service.get_active_plan_view().completed_count, 1)
        self.assertEqual(service.get_active_plan_view().steps[0].actual_minutes, 18)
        self.assertEqual(service.list_tutor_messages()[0].text, "旧计划的问题")
        service.activate_plan(second)
        self.assertEqual(service.get_active_plan_view().completed_count, 0)

    def test_delete_cascades_and_selects_first_remaining_then_empty(self):
        from app.db import get_connection

        first = self._adopt(goal="置顶计划")
        second = self._adopt(goal="另一历史计划")
        current = self._adopt(goal="删除的计划")
        service.send_tutor_message("删除这份聊天")
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO study_plan_notes (plan_id,text,created_at) VALUES (?,?,?)",
                (current, "删除笔记", "2026-11-23"),
            )
        service.pin_plan(first, True)
        service.delete_plan(current)
        self.assertEqual(service.get_active_plan_view().id, first)
        with get_connection() as connection:
            for table in ("study_plan_steps", "study_plan_notes", "study_plan_messages"):
                self.assertEqual(connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE plan_id=?", (current,)
                ).fetchone()[0], 0)
        service.delete_plan(second)
        self.assertEqual(service.get_active_plan_view().id, first)
        service.delete_plan(first)
        self.assertIsNone(service.get_active_plan_view())
        self.assertEqual(service.list_plans(), [])

    def test_unknown_plan_operations_preserve_selection(self):
        plan_id = self._adopt()
        for operation in (lambda: service.pin_plan(99999, True),
                          lambda: service.activate_plan(99999),
                          lambda: service.delete_plan(99999)):
            with self.assertRaises(StudyPlanError):
                operation()
            self.assertEqual(service.get_active_plan_view().id, plan_id)

    def test_complete_step_updates_progress_and_week_focus(self):
        self._adopt()
        step_id = service.get_active_plan_view().today_tasks[0].id
        updated = service.complete_step(step_id)
        self.assertEqual(updated.status, "done")
        self.assertEqual(updated.actual_minutes, 40)  # 没传 actual_minutes，落回 estimated_minutes
        view = service.get_active_plan_view()
        self.assertEqual(view.completed_count, 1)
        self.assertEqual(view.overall_percent, 50)
        today_minutes = next(d.minutes for d in view.week_focus if d.is_today)
        self.assertEqual(today_minutes, 40)

    def test_complete_step_with_explicit_minutes_overrides_estimate(self):
        self._adopt()
        step_id = service.get_active_plan_view().today_tasks[0].id
        updated = service.complete_step(step_id, actual_minutes=15)
        self.assertEqual(updated.actual_minutes, 15)

    def test_reopen_step_clears_completion(self):
        self._adopt()
        step_id = service.get_active_plan_view().today_tasks[0].id
        service.complete_step(step_id)
        reopened = service.reopen_step(step_id)
        self.assertEqual(reopened.status, "todo")
        self.assertIsNone(reopened.completed_at)
        self.assertIsNone(reopened.actual_minutes)

    def test_complete_unknown_step_raises(self):
        with self.assertRaises(StudyPlanError):
            service.complete_step(99999)

    def test_tutor_message_requires_active_plan(self):
        with self.assertRaises(StudyPlanError):
            service.send_tutor_message("你好")

    def test_tutor_message_round_trip_persists_history_and_notes(self):
        self._adopt()
        turn = service.send_tutor_message("我把负权边和 Dijkstra 搞混了")
        self.assertTrue(turn.reply)
        messages = service.list_tutor_messages()
        self.assertEqual([m.role for m in messages], ["user", "assistant"])
        self.assertEqual(messages[0].text, "我把负权边和 Dijkstra 搞混了")


class TutorAgentMockTests(unittest.TestCase):
    def test_mock_reply_mentions_context_and_message(self):
        turn = TutorAgent("mock").reply("学习目标：学 Rust", [], "怎么装环境？")
        self.assertIn("怎么装环境？", turn.reply)
        self.assertEqual(turn.note, "")


@patch.dict(os.environ, _MOCK_ENV)
class StudyPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "app.db")})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_active_is_null_then_populated_after_onboarding_select(self):
        with TestClient(app) as client:
            self.assertIsNone(client.get("/api/study-plan/active").json())

            start = client.post("/api/onboarding/start", json={"goal": "零基础，每周 5 小时，想学 Python"}).json()
            self.assertEqual(start["stage"], "recommend")
            option_id = start["options"][0]["option_id"]
            client.post(
                "/api/onboarding/select", json={"session_id": start["session_id"], "option_ids": [option_id]}
            )

            active = client.get("/api/study-plan/active").json()
            self.assertIsNotNone(active)
            self.assertTrue(active["steps"])

            step_id = active["steps"][0]["id"]
            completed = client.post(f"/api/study-plan/steps/{step_id}/complete", json={"actual_minutes": 20})
            self.assertEqual(completed.status_code, 200)
            self.assertEqual(completed.json()["completed_count"], 1)

            reopened = client.post(f"/api/study-plan/steps/{step_id}/reopen")
            self.assertEqual(reopened.json()["completed_count"], 0)

    def test_complete_unknown_step_is_404(self):
        with TestClient(app) as client:
            response = client.post("/api/study-plan/steps/99999/complete")
            self.assertEqual(response.status_code, 404)

    def test_plan_management_endpoints(self):
        with TestClient(app) as client:
            ids = [service.adopt_plan(goal, LearningPlan(
                goal=goal, summary=goal, selected_options=[], steps=[_step(1)]
            ), {}) for goal in ("first", "second")]
            self.assertEqual(len(client.get("/api/study-plan/plans").json()), 2)
            response = client.post(f"/api/study-plan/plans/{ids[0]}/pin", json={"pinned": True})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()[0]["id"], ids[0])
            response = client.post(f"/api/study-plan/plans/{ids[0]}/activate")
            self.assertEqual(response.json()["id"], ids[0])
            self.assertTrue(response.json()["pinned"])
            self.assertEqual(client.delete(f"/api/study-plan/plans/{ids[0]}").json()["id"], ids[1])
            self.assertIsNone(client.delete(f"/api/study-plan/plans/{ids[1]}").json())
            for path, method, body in (("pin", "post", {"pinned": True}),
                                       ("activate", "post", None), ("", "delete", None)):
                url = "/api/study-plan/plans/99999" + (f"/{path}" if path else "")
                self.assertEqual(client.request(method, url, json=body).status_code, 404)

    def test_tutor_endpoints_404_without_active_plan(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/study-plan/tutor/messages").status_code, 404)
            self.assertEqual(
                client.post("/api/study-plan/tutor/messages", json={"message": "你好"}).status_code, 404
            )

    def test_tutor_message_stream_after_plan_exists(self):
        with TestClient(app) as client:
            start = client.post("/api/onboarding/start", json={"goal": "零基础，每周 5 小时，想学 Python"}).json()
            option_id = start["options"][0]["option_id"]
            client.post("/api/onboarding/select", json={"session_id": start["session_id"], "option_ids": [option_id]})

            response = client.post("/api/study-plan/tutor/messages/stream", json={"message": "你好"})
            events = [line for line in response.text.splitlines() if line.strip()]
            self.assertTrue(any('"event": "result"' in line for line in events))


if __name__ == "__main__":
    unittest.main()

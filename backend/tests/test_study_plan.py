"""学习工作台（study_plan）的测试：调度算法、落库聚合、步骤完成/取消、TutorAgent mock 分支、
以及 API 层对「没有生效计划」的 404 处理。全部 mock，不调用真实接口。"""
import os
import tempfile
import unittest
from datetime import date, timedelta, timezone, datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents.workbench import TutorAgent
from app.db import init_database
from app.main import app
from app.schemas.onboarding import LearningPlan, PlanStep, ResourceOption
from app.schemas.resource import ResourceCreate
from app.services import resources as resource_service
from app.services import study_plan as service
from app.services.study_plan import StudyPlanError, schedule_steps

_MOCK_ENV = {"LLM_PROVIDER": "mock", "EXTERNAL_RETRIEVAL_PROVIDER": "mock"}


def _utc_today() -> date:
    # study_plan.py 的 _today() 用 UTC；用同一个时钟断言，避免本地时区在日界附近和 UTC 不一致导致假失败。
    return datetime.now(timezone.utc).date()


def _step(id, description="step", depends_on=None, resource_ref=None, estimated_minutes=30):
    return PlanStep(
        id=id, description=description, depends_on=depends_on or [], resource_ref=resource_ref,
        estimated_minutes=estimated_minutes,
    )


class ScheduleStepsTests(unittest.TestCase):
    def test_no_dependencies_all_scheduled_today(self):
        today = _utc_today().isoformat()
        dates = schedule_steps([_step(1), _step(2)])
        self.assertEqual(dates, {1: today, 2: today})

    def test_chain_of_dependencies_spreads_across_days(self):
        today = _utc_today()
        dates = schedule_steps([_step(1), _step(2, depends_on=[1]), _step(3, depends_on=[2])])
        self.assertEqual(dates[1], today.isoformat())
        self.assertEqual(dates[2], (today + timedelta(days=1)).isoformat())
        self.assertEqual(dates[3], (today + timedelta(days=2)).isoformat())

    def test_step_waits_for_latest_of_multiple_dependencies(self):
        today = _utc_today()
        dates = schedule_steps([_step(1), _step(2, depends_on=[1]), _step(3), _step(4, depends_on=[2, 3])])
        self.assertEqual(dates[4], (today + timedelta(days=2)).isoformat())  # 跟着更晚的依赖（2），不是 3

    def test_missing_or_cyclic_dependency_falls_back_to_no_dependency(self):
        today = _utc_today().isoformat()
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

    def _adopt(self, goal="学 Rust", steps=None, url="https://youtube.com/watch?v=1"):
        steps = steps or [
            _step(1, "看入门视频", resource_ref="yt-1", estimated_minutes=40),
            _step(2, "动手写第一个程序", depends_on=[1], estimated_minutes=60),
        ]
        plan = LearningPlan(goal=goal, selected_options=["yt-1"], steps=steps, summary="先看视频再动手")
        option = ResourceOption(
            option_id="yt-1", title="Rust 入门", type="video", source="YouTube",
            url=url, key_points=["讲变量和控制流"], reason="适合零基础入门",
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
        self.assertEqual(first.resource_summary, "适合零基础入门")  # 来自 option.reason
        self.assertEqual(first.resource_key_points, ["讲变量和控制流"])
        self.assertIsNone(first.resource_id)  # mock 渠道的资源没有入库，解析不到主键
        self.assertEqual(first.scheduled_date, _utc_today().isoformat())
        # 第一步今天就排了，没有未满足依赖，应该出现在「今日安排」里
        self.assertIn(first.id, [t.id for t in view.today_tasks])
        second = next(s for s in view.steps if s.step_no == 2)
        self.assertNotIn(second.id, [t.id for t in view.today_tasks])  # 依赖第一步，排到了明天

    def test_adopt_plan_resolves_resource_id_when_resource_is_in_db(self):
        # 材料练习上传的资源确实会进 resources 表；用它的 url 验证 adopt_plan 能解析出主键，
        # 供节点检测（step_check）判断"这一步关联的是不是一个真实入库的资源"。
        resource = resource_service.create_resource(
            ResourceCreate(source="upload", resource_type="document", url="https://example.com/doc-1", title="讲义")
        )
        self._adopt(url="https://example.com/doc-1")
        view = service.get_active_plan_view()
        first = next(s for s in view.steps if s.step_no == 1)
        self.assertEqual(first.resource_id, resource["id"])

    def test_adopting_new_plan_keeps_old_one_active(self):
        # 多计划并行：新计划不归档旧的，两条都应该出现在 list_active_plans() 里。
        self._adopt(goal="学 Rust")
        first_id = service.get_active_plan_view().id
        self._adopt(goal="学 Go")
        view = service.get_active_plan_view()  # 兼容包装：取"最近创建的一条"
        self.assertEqual(view.goal, "学 Go")
        self.assertNotEqual(view.id, first_id)
        summaries = service.list_active_plans()
        self.assertEqual({s.id for s in summaries}, {first_id, view.id})
        self.assertEqual({s.goal for s in summaries}, {"学 Rust", "学 Go"})

    def test_list_active_plans_reports_progress_per_plan(self):
        rust_id = self._adopt(goal="学 Rust")
        self._adopt(goal="学 Go")
        step_id = service.get_plan_view(rust_id).today_tasks[0].id
        service.complete_step(step_id)
        summaries = {s.id: s for s in service.list_active_plans()}
        self.assertEqual(summaries[rust_id].completed_count, 1)
        self.assertEqual(summaries[rust_id].total_count, 2)
        self.assertEqual(summaries[rust_id].overall_percent, 50)

    def test_get_plan_view_unknown_id_raises(self):
        with self.assertRaises(StudyPlanError):
            service.get_plan_view(99999)

    def test_get_today_overview_merges_steps_from_multiple_plans(self):
        rust_id = self._adopt(goal="学 Rust")
        go_id = self._adopt(goal="学 Go")
        items = service.get_today_overview()
        plan_ids = {item.plan_id for item in items}
        self.assertEqual(plan_ids, {rust_id, go_id})
        goals = {item.plan_id: item.plan_goal for item in items}
        self.assertEqual(goals[rust_id], "学 Rust")
        self.assertEqual(goals[go_id], "学 Go")

    def test_tutor_messages_are_isolated_per_plan(self):
        rust_id = self._adopt(goal="学 Rust")
        go_id = self._adopt(goal="学 Go")
        service.send_tutor_message(rust_id, "Rust 相关问题")
        service.send_tutor_message(go_id, "Go 相关问题")
        rust_messages = service.list_tutor_messages(rust_id)
        go_messages = service.list_tutor_messages(go_id)
        self.assertIn("Rust 相关问题", [m.text for m in rust_messages])
        self.assertNotIn("Rust 相关问题", [m.text for m in go_messages])
        self.assertIn("Go 相关问题", [m.text for m in go_messages])
        self.assertNotIn("Go 相关问题", [m.text for m in rust_messages])

    def test_pin_order_survives_reload_without_affecting_concurrent_plans(self):
        # 多计划并行下置顶只影响 list_active_plans() 的排序，不存在"切换唯一 active 计划"，
        # 两条计划置顶前后都应该同时出现在列表里。
        first = self._adopt(goal="旧计划")
        second = self._adopt(goal="新计划")
        self.assertEqual([p.id for p in service.list_active_plans()], [second, first])
        service.pin_plan(first, True)
        init_database()  # 重启/重新建表不应该清掉 pinned_at
        self.assertEqual([p.id for p in service.list_active_plans()], [first, second])
        self.assertTrue(service.list_active_plans()[0].pinned)
        service.pin_plan(first, True)  # 重复置顶保持原排序，不刷新时间戳
        service.pin_plan(first, False)
        self.assertEqual([p.id for p in service.list_active_plans()], [second, first])

    def test_delete_plan_cascades_and_leaves_others_untouched(self):
        from app.db import get_connection

        first = self._adopt(goal="保留的计划")
        current = self._adopt(goal="要删除的计划")
        service.send_tutor_message(current, "删除这份聊天")
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO study_plan_notes (plan_id,text,created_at) VALUES (?,?,?)",
                (current, "删除笔记", "2026-11-23"),
            )
        service.delete_plan(current)
        self.assertEqual({p.id for p in service.list_active_plans()}, {first})
        with get_connection() as connection:
            for table in ("study_plan_steps", "study_plan_notes", "study_plan_messages"):
                self.assertEqual(connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE plan_id=?", (current,)
                ).fetchone()[0], 0)
        service.delete_plan(first)
        self.assertEqual(service.list_active_plans(), [])

    def test_unknown_plan_operations_raise_and_leave_existing_plan_intact(self):
        plan_id = self._adopt()
        for operation in (lambda: service.pin_plan(99999, True), lambda: service.delete_plan(99999)):
            with self.assertRaises(StudyPlanError):
                operation()
            self.assertEqual([p.id for p in service.list_active_plans()], [plan_id])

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
            service.send_tutor_message(1, "你好")

    def test_tutor_message_round_trip_persists_history_and_notes(self):
        plan_id = self._adopt()
        turn = service.send_tutor_message(plan_id, "我把负权边和 Dijkstra 搞混了")
        self.assertTrue(turn.reply)
        messages = service.list_tutor_messages(plan_id)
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
            self.assertEqual(response.json()[0]["id"], ids[0])  # 置顶的排最前
            self.assertTrue(response.json()[0]["pinned"])
            after_delete = client.delete(f"/api/study-plan/plans/{ids[0]}")
            self.assertEqual([p["id"] for p in after_delete.json()], [ids[1]])
            self.assertEqual(client.delete(f"/api/study-plan/plans/{ids[1]}").json(), [])
            for path, method, body in (("pin", "post", {"pinned": True}), ("", "delete", None)):
                url = "/api/study-plan/plans/99999" + (f"/{path}" if path else "")
                self.assertEqual(client.request(method, url, json=body).status_code, 404)

    def test_tutor_endpoints_404_without_active_plan(self):
        with TestClient(app) as client:
            self.assertEqual(
                client.get("/api/study-plan/tutor/messages", params={"plan_id": 1}).status_code, 404
            )
            self.assertEqual(
                client.post(
                    "/api/study-plan/tutor/messages", params={"plan_id": 1}, json={"message": "你好"}
                ).status_code,
                404,
            )

    def test_tutor_message_stream_after_plan_exists(self):
        with TestClient(app) as client:
            start = client.post("/api/onboarding/start", json={"goal": "零基础，每周 5 小时，想学 Python"}).json()
            option_id = start["options"][0]["option_id"]
            client.post("/api/onboarding/select", json={"session_id": start["session_id"], "option_ids": [option_id]})
            plan_id = client.get("/api/study-plan/active").json()["id"]

            response = client.post(
                "/api/study-plan/tutor/messages/stream", params={"plan_id": plan_id}, json={"message": "你好"}
            )
            events = [line for line in response.text.splitlines() if line.strip()]
            self.assertTrue(any('"event": "result"' in line for line in events))

    def _adopt_via_onboarding(self, client, goal):
        start = client.post("/api/onboarding/start", json={"goal": goal}).json()
        option_id = start["options"][0]["option_id"]
        client.post("/api/onboarding/select", json={"session_id": start["session_id"], "option_ids": [option_id]})

    def test_plans_endpoint_lists_multiple_active_plans(self):
        with TestClient(app) as client:
            self._adopt_via_onboarding(client, "零基础，每周 5 小时，想学 Python")
            self._adopt_via_onboarding(client, "有基础，每周 3 小时，想学 Rust")
            plans = client.get("/api/study-plan/plans").json()
            self.assertEqual(len(plans), 2)

    def test_plan_detail_endpoint_returns_single_plan(self):
        with TestClient(app) as client:
            self._adopt_via_onboarding(client, "零基础，每周 5 小时，想学 Python")
            plan_id = client.get("/api/study-plan/plans").json()[0]["id"]
            detail = client.get(f"/api/study-plan/plans/{plan_id}")
            self.assertEqual(detail.status_code, 200)
            self.assertTrue(detail.json()["steps"])
            self.assertEqual(client.get("/api/study-plan/plans/99999").status_code, 404)

    def test_today_endpoint_merges_steps_from_multiple_plans(self):
        with TestClient(app) as client:
            self._adopt_via_onboarding(client, "零基础，每周 5 小时，想学 Python")
            self._adopt_via_onboarding(client, "有基础，每周 3 小时，想学 Rust")
            plan_ids = {p["id"] for p in client.get("/api/study-plan/plans").json()}
            today = client.get("/api/study-plan/today").json()
            self.assertEqual({item["plan_id"] for item in today}, plan_ids)

    def test_complete_step_returns_the_step_own_plan_not_global_active(self):
        # 回归：多计划并行后，完成第一条计划的步骤不应该返回第二条（更晚创建的）计划的视图。
        with TestClient(app) as client:
            self._adopt_via_onboarding(client, "零基础，每周 5 小时，想学 Python")
            plans = client.get("/api/study-plan/plans").json()
            first_plan_id = min(p["id"] for p in plans)
            self._adopt_via_onboarding(client, "有基础，每周 3 小时，想学 Rust")
            first_plan = client.get(f"/api/study-plan/plans/{first_plan_id}").json()
            step_id = first_plan["steps"][0]["id"]
            completed = client.post(f"/api/study-plan/steps/{step_id}/complete")
            self.assertEqual(completed.json()["id"], first_plan_id)


if __name__ == "__main__":
    unittest.main()

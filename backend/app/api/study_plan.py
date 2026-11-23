"""学习工作台：支持多计划并行（/plans 列表 + /plans/{id} 详情 + /today 跨计划合并安排），
勾选/取消完成步骤、和 TutorAgent 对话（按 plan_id 隔离）。

计划本身只能通过 /api/onboarding/select 生成（见 services/onboarding.py 的 adopt_plan 调用）；
这里提供计划列表（支持置顶排序）、置顶和删除，不提供归档/切换"唯一 active 计划"——多计划
并行下所有生效计划本来就同时展示，没有这个概念。挂在 /api/study-plan 下，和已有的
/api/planning/run（Planner/Executor/Critic 循环，另一套东西）区分开。
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.llm import LLMError
from app.api.streaming import make_stream_endpoint
from app.schemas.study_plan import (
    ActivePlanView,
    ChatMessage,
    CompleteStepRequest,
    PinPlanRequest,
    PlanSummary,
    StepCheckResultView,
    StepCheckView,
    SubmitCheckRequest,
    TodayStepItem,
    TutorMessageRequest,
    TutorTurn,
)
from app.services import step_check as check_service
from app.services import study_plan as service
from app.services.step_check import StepCheckError
from app.services.study_plan import StudyPlanError

router = APIRouter()

_ERROR_MAP = {StudyPlanError: 404, LLMError: 502}
_CHECK_ERROR_MAP = {StudyPlanError: 404, StepCheckError: 422, LLMError: 502}


@router.get("/study-plan/active", response_model=ActivePlanView | None)
def get_active_plan():
    """兼容端点：不指定 plan_id 时返回"最近创建的一条生效计划"，没有生效计划则返回 null
    （前端据此展示「去 /onboarding 生成一份」的空态）。多计划场景下新前端代码改用
    /study-plan/plans 和 /study-plan/plans/{plan_id}。"""
    return service.get_active_plan_view()


@router.get("/study-plan/plans", response_model=list[PlanSummary])
def list_plans():
    """所有生效计划的摘要，供侧栏计划列表渲染（置顶排最前）。"""
    return service.list_active_plans()


@router.get("/study-plan/plans/{plan_id}", response_model=ActivePlanView)
def get_plan(plan_id: int):
    try:
        return service.get_plan_view(plan_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/study-plan/today", response_model=list[TodayStepItem])
def get_today():
    """跨所有生效计划合并"今日安排"（产品决策：默认合并展示）。"""
    return service.get_today_overview()


@router.post("/study-plan/plans/{plan_id}/pin", response_model=list[PlanSummary])
def pin_plan(plan_id: int, request: PinPlanRequest):
    try:
        service.pin_plan(plan_id, request.pinned)
    except StudyPlanError as error:
        raise HTTPException(404, str(error)) from error
    return service.list_active_plans()


@router.delete("/study-plan/plans/{plan_id}", response_model=list[PlanSummary])
def delete_plan(plan_id: int):
    try:
        service.delete_plan(plan_id)
    except StudyPlanError as error:
        raise HTTPException(404, str(error)) from error
    return service.list_active_plans()


@router.post("/study-plan/steps/{step_id}/complete", response_model=ActivePlanView)
def complete_step(step_id: int, request: CompleteStepRequest | None = None):
    try:
        step = service.complete_step(step_id, (request.actual_minutes if request else None))
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return service.get_plan_view(step.plan_id)


@router.post("/study-plan/steps/{step_id}/reopen", response_model=ActivePlanView)
def reopen_step(step_id: int):
    try:
        step = service.reopen_step(step_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return service.get_plan_view(step.plan_id)


@router.get("/study-plan/tutor/messages", response_model=list[ChatMessage])
def get_tutor_messages(plan_id: int):
    try:
        return service.list_tutor_messages(plan_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/study-plan/tutor/messages", response_model=TutorTurn)
def post_tutor_message(plan_id: int, request: TutorMessageRequest):
    try:
        return service.send_tutor_message(plan_id, request.message)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/study-plan/tutor/messages/stream")
def post_tutor_message_stream(plan_id: int, request: TutorMessageRequest) -> StreamingResponse:
    """同上，NDJSON 流式版本：推送 TutorAgent 调用的工具事件，和 onboarding 的 */stream 一致。"""
    return make_stream_endpoint(lambda: service.send_tutor_message(plan_id, request.message), _ERROR_MAP)


# ---- 节点掌握度检测：完成一个步骤后自动判断轨道、出题、评分、按需插入补救步骤 ------------

def _start_check(step_id: int) -> StepCheckView | None:
    try:
        return check_service.start_check(step_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/study-plan/steps/{step_id}/check", response_model=StepCheckView | None)
def start_check(step_id: int):
    """没有可用素材（既没有已就绪的上传材料，步骤也没有描述/资源简介）时返回 null，
    前端据此不展示检测入口，不是报错。"""
    return _start_check(step_id)


@router.post("/study-plan/steps/{step_id}/check/stream")
def start_check_stream(step_id: int) -> StreamingResponse:
    """同上，NDJSON 流式版本（轨道 A 复用材料练习流水线，本身不发工具事件；轨道 B 会推送
    出题 Agent 的调用过程，和 onboarding/tutor 的 */stream 一致）。"""
    return make_stream_endpoint(lambda: _start_check(step_id), _CHECK_ERROR_MAP)


@router.get("/study-plan/checks/{check_id}", response_model=StepCheckView)
def get_check(check_id: str):
    try:
        return check_service.get_check(check_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _submit_check(check_id: str, answers: dict[str, str]) -> StepCheckResultView:
    try:
        return check_service.submit_check(check_id, answers)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except StepCheckError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/study-plan/checks/{check_id}/submit", response_model=StepCheckResultView)
def submit_check(check_id: str, request: SubmitCheckRequest):
    return _submit_check(check_id, request.answers)


@router.post("/study-plan/checks/{check_id}/submit/stream")
def submit_check_stream(check_id: str, request: SubmitCheckRequest) -> StreamingResponse:
    """同上，NDJSON 流式版本：推送评分 Agent 的调用过程。"""
    return make_stream_endpoint(lambda: _submit_check(check_id, request.answers), _CHECK_ERROR_MAP)

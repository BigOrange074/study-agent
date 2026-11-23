"""学习工作台：读当前生效计划、勾选/取消完成步骤、和 TutorAgent 对话。

计划本身只能通过 /api/onboarding/select 生成（见 services/onboarding.py 的 adopt_plan 调用），
这里提供历史计划列表、切换、置顶和删除。挂在 /api/study-plan 下，和已有的 /api/planning/run
（Planner/Executor/Critic 循环，另一套东西）区分开。
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.llm import LLMError
from app.api.streaming import make_stream_endpoint
from app.schemas.study_plan import ActivePlanView, ChatMessage, CompleteStepRequest, PinPlanRequest, PlanSummary, TutorMessageRequest, TutorTurn
from app.services import study_plan as service
from app.services.study_plan import StudyPlanError

router = APIRouter()

_ERROR_MAP = {StudyPlanError: 404, LLMError: 502}


@router.get("/study-plan/active", response_model=ActivePlanView | None)
def get_active_plan():
    """当前没有生效计划时返回 null，前端据此展示「去 /onboarding 生成一份」的空态。"""
    return service.get_active_plan_view()


@router.get("/study-plan/plans", response_model=list[PlanSummary])
def list_plans():
    return service.list_plans()


@router.post("/study-plan/plans/{plan_id}/pin", response_model=list[PlanSummary])
def pin_plan(plan_id: int, request: PinPlanRequest):
    try:
        service.pin_plan(plan_id, request.pinned)
    except StudyPlanError as error:
        raise HTTPException(404, str(error)) from error
    return service.list_plans()


@router.post("/study-plan/plans/{plan_id}/activate", response_model=ActivePlanView)
def activate_plan(plan_id: int):
    try:
        service.activate_plan(plan_id)
    except StudyPlanError as error:
        raise HTTPException(404, str(error)) from error
    return service.get_active_plan_view()


@router.delete("/study-plan/plans/{plan_id}", response_model=ActivePlanView | None)
def delete_plan(plan_id: int):
    try:
        service.delete_plan(plan_id)
    except StudyPlanError as error:
        raise HTTPException(404, str(error)) from error
    return service.get_active_plan_view()


@router.post("/study-plan/steps/{step_id}/complete", response_model=ActivePlanView)
def complete_step(step_id: int, request: CompleteStepRequest | None = None):
    try:
        service.complete_step(step_id, (request.actual_minutes if request else None))
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return service.get_active_plan_view()


@router.post("/study-plan/steps/{step_id}/reopen", response_model=ActivePlanView)
def reopen_step(step_id: int):
    try:
        service.reopen_step(step_id)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return service.get_active_plan_view()


@router.get("/study-plan/tutor/messages", response_model=list[ChatMessage])
def get_tutor_messages():
    try:
        return service.list_tutor_messages()
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/study-plan/tutor/messages", response_model=TutorTurn)
def post_tutor_message(request: TutorMessageRequest):
    try:
        return service.send_tutor_message(request.message)
    except StudyPlanError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/study-plan/tutor/messages/stream")
def post_tutor_message_stream(request: TutorMessageRequest) -> StreamingResponse:
    """同上，NDJSON 流式版本：推送 TutorAgent 调用的工具事件，和 onboarding 的 */stream 一致。"""
    return make_stream_endpoint(lambda: service.send_tutor_message(request.message), _ERROR_MAP)

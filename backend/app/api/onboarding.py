from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.llm import LLMError
from app.agents.onboarding.external_errors import ExternalRetrievalError
from app.api.streaming import make_stream_endpoint
from app.config import get_llm_provider
from app.schemas.onboarding import (
    ClarifyRequest,
    ClarifyStageResponse,
    PlanStageResponse,
    RecommendStageResponse,
    SelectRequest,
    StartRequest,
)
from app.services.onboarding import OnboardingError, OnboardingService

router = APIRouter()


def _service() -> OnboardingService:
    return OnboardingService(get_llm_provider())


@router.post("/onboarding/start", response_model=ClarifyStageResponse | RecommendStageResponse)
def start_onboarding(request: StartRequest):
    """接收用户的学习目标；信息不够时返回追问问题，足够时直接返回推荐资源。"""
    try:
        return _service().start(request.goal)
    except (LLMError, ExternalRetrievalError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/onboarding/clarify", response_model=ClarifyStageResponse | RecommendStageResponse)
def clarify_onboarding(request: ClarifyRequest):
    """提交追问问题的回答；可能再次追问（最多一轮），之后返回推荐资源。"""
    try:
        return _service().clarify(request.session_id, request.answers)
    except OnboardingError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (LLMError, ExternalRetrievalError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/onboarding/select", response_model=PlanStageResponse)
def select_onboarding(request: SelectRequest):
    """用户从推荐列表里选定资源后，生成具体的学习计划。"""
    try:
        return _service().select(request.session_id, request.option_ids)
    except OnboardingError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (LLMError, ExternalRetrievalError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


# ---- 流式版本：边执行边推送工具调用事件（NDJSON，一行一个 JSON），见 api/streaming.py ----
#
# 前端用 fetch + ReadableStream 逐行读取，用来在对话里实时展示"正在调用哪个 Agent / 工具"。
# 事件类型：
#   {"event": "tool", ...}                       见 agents/progress.py 的 tool_call()
#   {"event": "result", "data": <阶段响应>}       与上面同步接口的返回体完全一致
#   {"event": "error", "status": 404|502|500, "detail": "..."}

_ERROR_MAP = {OnboardingError: 404, (LLMError, ExternalRetrievalError): 502}


@router.post("/onboarding/start/stream")
def start_onboarding_stream(request: StartRequest) -> StreamingResponse:
    """同 /onboarding/start，但以 NDJSON 流的形式实时推送工具调用进度。"""
    return make_stream_endpoint(lambda: _service().start(request.goal), _ERROR_MAP)


@router.post("/onboarding/clarify/stream")
def clarify_onboarding_stream(request: ClarifyRequest) -> StreamingResponse:
    """同 /onboarding/clarify，流式版本。"""
    return make_stream_endpoint(lambda: _service().clarify(request.session_id, request.answers), _ERROR_MAP)


@router.post("/onboarding/select/stream")
def select_onboarding_stream(request: SelectRequest) -> StreamingResponse:
    """同 /onboarding/select，流式版本。"""
    return make_stream_endpoint(lambda: _service().select(request.session_id, request.option_ids), _ERROR_MAP)

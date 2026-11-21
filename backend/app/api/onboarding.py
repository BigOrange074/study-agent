from fastapi import APIRouter, HTTPException

from app.agents.llm import LLMError
from app.agents.onboarding.external_errors import ExternalRetrievalError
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

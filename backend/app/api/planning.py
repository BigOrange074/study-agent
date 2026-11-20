from fastapi import APIRouter, HTTPException

from app.agents import LLMError, make_llm
from app.config import get_llm_provider
from app.schemas.planning import PlanningRequest, PlanningResponse
from app.services.planning import PlanError, PlanningService

router = APIRouter()


@router.post("/planning/run", response_model=PlanningResponse)
def run_planning(request: PlanningRequest) -> PlanningResponse:
    """Run the Planner -> Executor -> Critic loop for a learning goal (sync; may take a while)."""
    provider = get_llm_provider()
    try:
        service = PlanningService(make_llm(provider), provider=provider, max_rounds=request.max_rounds)
        return service.run(request.goal)
    except PlanError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

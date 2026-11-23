from fastapi import APIRouter, HTTPException
from langchain.agents.structured_output import StructuredOutputValidationError
from openai import APIConnectionError, APITimeoutError
from pydantic import ValidationError

from app.agents.llm import LLMError
from app.schemas.learning_profile import ProfileRequest, ProfileResponse
from app.services.learning_profile import build_profile

router = APIRouter(prefix="/learning-profile", tags=["learning-profile"])


@router.post("", response_model=ProfileResponse, response_model_exclude_none=True)
def preview(body: ProfileRequest | None = None):
    """省略请求体或 query 生成整体画像；字符串或字符串列表生成领域画像。"""
    try:
        return build_profile(
            body.query if body else None,
            include_details=body.include_details if body else False,
        )
    except APITimeoutError as exc:
        raise HTTPException(504, "画像模型请求超时，请重试") from exc
    except (
        LLMError,
        APIConnectionError,
        ValidationError,
        StructuredOutputValidationError,
    ) as exc:
        raise HTTPException(502, "学习画像生成失败，请检查模型连接或重试") from exc

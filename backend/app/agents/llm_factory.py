"""LangChain 模型工厂：真实调用走 LangChain + DeepSeek（OpenAI 兼容接口）。

mock 模式不经过这里——三个 agent 在 LLM_PROVIDER=mock 时各自用确定性的 Python 逻辑
返回结果，离线、免费、可在测试里稳定运行；LLM_PROVIDER=deepseek 时才真正构建
LangChain 的 ChatOpenAI 并通过 LCEL（prompt | llm.with_structured_output(...)）调用。
"""
from functools import lru_cache
from typing import TypeVar

from pydantic import BaseModel

from app.agents.llm import LLMError
from app.config import get_deepseek_settings

T = TypeVar("T", bound=BaseModel)


@lru_cache(maxsize=1)
def get_chat_model(temperature: float = 0.3):
    from langchain_openai import ChatOpenAI

    settings = get_deepseek_settings()
    if not settings["api_key"]:
        raise LLMError("DEEPSEEK_API_KEY 未设置：请在 backend/.env 或环境变量中配置")
    return ChatOpenAI(
        model=settings["model"],
        api_key=settings["api_key"],
        base_url=settings["base_url"],
        temperature=temperature,
        # Structured output requires a named tool, incompatible with thinking.
        extra_body={"thinking": {"type": "disabled"}},
        timeout=120.0,
    )


def structured(schema: type[T]):
    """DeepSeek 不支持 OpenAI 的严格 json_schema 模式，只走 tool/function-calling。
    所有需要结构化输出的 agent 都应该通过这里拿 runnable，不要直接调用
    get_chat_model().with_structured_output(...)。"""
    return get_chat_model().with_structured_output(schema, method="function_calling")

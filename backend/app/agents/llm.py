"""LLM core: every agent depends only on LLMClient, so providers can be swapped via LLM_PROVIDER."""
import json
from abc import ABC, abstractmethod

from app.config import get_deepseek_settings, get_llm_provider

Message = dict[str, str]  # {"role": "user" | "assistant", "content": "..."}


class LLMError(RuntimeError):
    """Model call failed or returned unusable output."""


class LLMClient(ABC):
    @abstractmethod
    def complete(self, system: str, messages: list[Message], json_mode: bool = False) -> str:
        """Return the model's text reply for a system prompt and conversation."""


class MockLLM(LLMClient):
    """Offline mock used by tests and local learning; answers by the [ROLE:xxx] tag in the system prompt."""

    def complete(self, system: str, messages: list[Message], json_mode: bool = False) -> str:
        task = messages[-1]["content"]
        if "[ROLE:planner]" in system:
            return json.dumps(
                {
                    "steps": [
                        {"id": 1, "description": "梳理目标并收集相关信息", "depends_on": []},
                        {"id": 2, "description": "根据信息制定具体方案", "depends_on": [1]},
                        {"id": 3, "description": "整理并输出最终结果", "depends_on": [2]},
                    ]
                },
                ensure_ascii=False,
            )
        if "[ROLE:critic]" in system:
            return json.dumps({"approved": True, "feedback": "mock: 结果可接受"}, ensure_ascii=False)
        return f"[mock executor] {task.splitlines()[-1][:80]}"


class DeepSeekLLM(LLMClient):
    """DeepSeek via its OpenAI-compatible Chat Completions API."""

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 120.0):
        if not api_key:
            raise LLMError("DEEPSEEK_API_KEY 未设置：请在 backend/.env 或环境变量中配置")
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        self.model = model

    def complete(self, system: str, messages: list[Message], json_mode: bool = False) -> str:
        from openai import OpenAIError

        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                **kwargs,
            )
        except OpenAIError as error:
            raise LLMError(f"DeepSeek 调用失败: {error}") from error
        content = response.choices[0].message.content
        if not content:
            raise LLMError("DeepSeek 返回了空内容")
        return content


def make_llm(provider: str | None = None) -> LLMClient:
    provider = (provider or get_llm_provider()).lower()
    if provider == "mock":
        return MockLLM()
    if provider == "deepseek":
        return DeepSeekLLM(**get_deepseek_settings())
    raise LLMError(f"未知的 LLM_PROVIDER: {provider}")

import json
import re
from typing import Any

from app.agents.llm import LLMClient, LLMError


class Agent:
    """Base agent: one role = one system prompt + one LLM."""

    name = "agent"
    role_tag = ""  # embedded in the system prompt; MockLLM routes on it
    system_prompt = ""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    @property
    def system(self) -> str:
        return f"[ROLE:{self.role_tag}]\n{self.system_prompt}"

    def ask(self, content: str, json_mode: bool = False) -> str:
        return self.llm.complete(self.system, [{"role": "user", "content": content}], json_mode=json_mode)

    def ask_json(self, content: str) -> Any:
        text = self.ask(content, json_mode=True)
        match = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
        try:
            return json.loads(match.group(1) if match else text)
        except json.JSONDecodeError as error:
            raise LLMError(f"{self.name} 返回的不是合法 JSON: {text[:200]}") from error

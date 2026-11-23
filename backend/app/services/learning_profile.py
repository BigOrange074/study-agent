"""画像查询只读现有数据，结果供规划调用方消费。"""

from datetime import datetime, timezone

from app.agents.learning_profile import infer_profile
from app.agents.llm import LLMError
from app.schemas.learning_profile import ProfileResponse
from app.tools.learning_profile import build_profile_tools


def build_profile(
    query: str | list[str] | None = None, model=None, include_details: bool = False
) -> ProfileResponse:
    queries = [query] if isinstance(query, str) else (query or [])
    queries = list(dict.fromkeys(value.strip() for value in queries if value.strip()))
    tools, evidence, calls = build_profile_tools()
    output = infer_profile(queries, tools, model=model)
    if not calls:
        raise LLMError("画像 Agent 未查询实际记录")
    for item in [*output.findings, *output.planning_considerations]:
        if any(ref not in evidence for ref in item.evidence_refs):
            raise LLMError("画像引用了未查询到的来源")
    return ProfileResponse(
        **output.model_dump(),
        mode="focused" if queries else "overall",
        original_query=queries,
        generated_at=datetime.now(timezone.utc).isoformat(),
        sources_consulted=list(evidence)
        if include_details
        else list(
            dict.fromkeys(
                ref
                for item in [*output.findings, *output.planning_considerations]
                for ref in item.evidence_refs
            )
        ),
        tool_calls=calls if include_details else None,
        evidence=list(evidence.values()) if include_details else None,
    )

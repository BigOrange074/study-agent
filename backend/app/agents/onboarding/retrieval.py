"""检索工具：

- search_user_context: 默认模拟实现；USER_CONTEXT_PROVIDER=profile 时改为调用真实的学习画像
  Agent（services/learning_profile.build_profile()，36b07d1 合并进来的独立只读模块），把它的
  推断摘要拼成一条 snippet。默认仍是 mock，离线开发/测试不受影响；画像查询失败
  （LLMError，比如新用户数据库完全为空时 Agent 没有查到任何记录）会降级回 mock 文案，
  不会让整个 onboarding 流程因此报 502。
- search_external_resources: 默认模拟实现；通过 EXTERNAL_RETRIEVAL_PROVIDER（逗号分隔，可同时
  启用多个）接入真实渠道：
    - local_xhs：本机 Chrome 抓取小红书搜索结果和笔记正文，不调用付费接口
    - apify_xhs：Apify 小红书 (rednote) 爬虫，按量计费
    - youtube：YouTube Data API，免费配额（按次数限额，不是金钱）
  两个真实渠道都优先查本地缓存（resources 表）再决定是否真的调用外部接口，见 resource_cache.py。

两者的输出结构（UserContextSnippet / ExternalResource）保持不变，
所以替换/新增真实实现时，上层的 agent 和 service 不需要修改。
"""
from app.agents.progress import tool_call
from app.config import get_external_retrieval_providers, get_user_context_provider
from app.schemas.onboarding import ExternalResource, UserContextSnippet

# 模拟的"用户历史/画像"数据，代替未来的数据库查询。
_MOCK_USER_PROFILE = {
    "level": "有一定编程基础，学过 Python 基础语法",
    "time_budget": "工作日每天约 1 小时，周末可以多一些",
    "preference": "喜欢边做项目边学习，不太喜欢纯看书",
}


def search_user_context(query: str) -> list[UserContextSnippet]:
    """默认模拟实现；USER_CONTEXT_PROVIDER=profile 时调用真实画像 Agent，失败则降级回 mock。"""
    if get_user_context_provider() != "profile":
        return _mock_user_context(query)
    from app.agents.llm import LLMError
    from app.services.learning_profile import build_profile

    try:
        with tool_call("learning_profile", "查询学习画像", detail=query) as call:
            profile = build_profile(query=query)
            call.result = "已获取真实学习画像"
    except LLMError:
        return _mock_user_context(query)

    content = profile.summary or profile.learning_context
    if profile.missing_information:
        content += "；" + "；".join(profile.missing_information)
    return [UserContextSnippet(source="learning_profile", content=content)]


def _mock_user_context(query: str) -> list[UserContextSnippet]:
    """模拟实现：返回固定的用户画像信息，标注为 mock 以便和真实数据区分。"""
    return [
        UserContextSnippet(
            source="user_profile(mock)",
            content=(
                f"针对检索「{query}」：用户水平 - {_MOCK_USER_PROFILE['level']}；"
                f"可投入时间 - {_MOCK_USER_PROFILE['time_budget']}；"
                f"学习偏好 - {_MOCK_USER_PROFILE['preference']}。"
            ),
        )
    ]


def search_external_resources(query: str) -> list[ExternalResource]:
    """按 EXTERNAL_RETRIEVAL_PROVIDER 分发，可以逗号分隔同时启用多个真实渠道，结果会合并返回。
    默认（或显式设置为 mock）时只走离线模拟实现。"""
    providers = get_external_retrieval_providers()
    if providers == ["mock"]:
        return _search_mock_tracked(query)

    results: list[ExternalResource] = []
    for provider in providers:
        if provider == "mock":
            results.extend(_search_mock_tracked(query))
        elif provider == "local_xhs":
            from app.agents.onboarding import local_xhs
            from app.agents.onboarding.resource_cache import search_with_cache

            results.extend(search_with_cache(
                "xiaohongshu", query, local_xhs.fetch, tool_name="local_xhs_search"
            ))
        elif provider == "apify_xhs":
            from app.agents.onboarding import apify_xhs
            from app.agents.onboarding.resource_cache import search_with_cache

            results.extend(search_with_cache("xiaohongshu", query, apify_xhs.fetch))
        elif provider == "youtube":
            from app.agents.onboarding import youtube
            from app.agents.onboarding.resource_cache import search_with_cache

            results.extend(search_with_cache("youtube", query, youtube.fetch))
        else:
            raise ValueError(f"未知的 EXTERNAL_RETRIEVAL_PROVIDER: {provider!r}")
    return results


def _search_mock_tracked(query: str) -> list[ExternalResource]:
    with tool_call("mock_search", "模拟资源检索", detail=query) as call:
        results = _search_mock(query)
        call.result = f"返回 {len(results)} 条模拟结果"
        return results


def _search_mock(query: str) -> list[ExternalResource]:
    """模拟实现：返回固定格式的课程/视频/书籍候选，代替未来的爬虫/搜索结果。"""
    templates = [
        ("course", "Coursera", f"{query} 专项课程", "https://www.coursera.org/mock-course",
         "系统讲解核心概念，含练习与结业证书"),
        ("video", "YouTube", f"{query} 实战教程合集", "https://www.youtube.com/mock-playlist",
         "免费视频教程，偏向案例和动手实践"),
        ("book", "O'Reilly", f"{query} 权威指南", "https://www.oreilly.com/mock-book",
         "经典书籍，体系完整，适合打牢基础"),
    ]
    query_tag = abs(hash(query)) % 1000
    return [
        ExternalResource(
            resource_id=f"r-{query_tag}-{i}",
            title=title, type=rtype, source=source, url=url, summary=summary,
        )
        for i, (rtype, source, title, url, summary) in enumerate(templates)
    ]

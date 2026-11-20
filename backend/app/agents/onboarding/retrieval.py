"""检索工具：

- search_user_context: 仍是模拟实现，未来应查询用户画像 / 历史学习记录（数据库或向量检索）。
- search_external_resources: 默认模拟实现；设置 EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs 后，
  会调用 Apify 的小红书 (rednote) 爬虫获取真实笔记，并优先查本地缓存（resources 表）再决定
  是否真的花钱调用（见 resource_cache.py）。

两者的输出结构（UserContextSnippet / ExternalResource）保持不变，
所以替换/新增真实实现时，上层的 agent 和 service 不需要修改。
"""
from app.config import get_external_retrieval_provider
from app.schemas.onboarding import ExternalResource, UserContextSnippet

# 模拟的"用户历史/画像"数据，代替未来的数据库查询。
_MOCK_USER_PROFILE = {
    "level": "有一定编程基础，学过 Python 基础语法",
    "time_budget": "工作日每天约 1 小时，周末可以多一些",
    "preference": "喜欢边做项目边学习，不太喜欢纯看书",
}


def search_user_context(query: str) -> list[UserContextSnippet]:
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
    """按 EXTERNAL_RETRIEVAL_PROVIDER 选择实现：mock（默认）或 apify_xhs（真实、按量计费）。"""
    provider = get_external_retrieval_provider()
    if provider == "apify_xhs":
        from app.agents.onboarding.resource_cache import search_xiaohongshu_cached

        return search_xiaohongshu_cached(query)
    return _search_mock(query)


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

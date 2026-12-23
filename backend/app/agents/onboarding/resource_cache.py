"""外部资源的本地缓存层：优先查 resources 表，没有命中才真正调用付费/限额接口（省钱/省配额）。

数据库访问全部复用 backend/app/services/resources.py 提供的 CRUD（teammate 实现），这里只做
一件通用的事：按关键词匹配本地缓存、把新抓到的结果写回去，并在重复命中时合并搜索词标签，不
重复定义任何 SQL 或表结构。每个真实渠道（apify_xhs、youtube...）只需要提供一个 fetch 函数，
不需要各自实现缓存逻辑——见 search_with_cache()。
"""
from dataclasses import dataclass, field
from typing import Callable

from app.agents.progress import tool_call
from app.schemas.onboarding import ExternalResource
from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.services import resources as resource_service

_CACHE_SCAN_LIMIT = 100  # resources 表 CRUD 的 limit 上限就是 100；每个渠道的数据量不会大，线性扫描足够

# resources 表里的 source 是内部标识（英文，参与唯一约束），这里映射成展示给用户的中文/品牌名。
_DISPLAY_SOURCE = {"xiaohongshu": "小红书", "youtube": "YouTube"}
_RESOURCE_ID_PREFIX = {"xiaohongshu": "xhs", "youtube": "yt"}


@dataclass
class CacheableItem:
    """一次真实检索命中的单条结果：resource 是展示给用户的事实字段（标题/链接/来源/简介），
    author/content/metadata 是额外要存进 resources 表、但不直接展示的信息。"""

    source_id: str
    resource: ExternalResource
    author: str | None = None
    content: str | None = None
    metadata: dict = field(default_factory=dict)


def search_with_cache(
    source: str,
    query: str,
    fetch: Callable[[str], list[CacheableItem]],
    *,
    tool_name: str | None = None,
) -> list[ExternalResource]:
    """先查本地缓存；命中就直接返回、不花钱/不耗配额。没有命中才真正调用 fetch，并把结果写回缓存。"""
    label = f"{_DISPLAY_SOURCE.get(source, source)} 搜索"
    with tool_call(tool_name or f"{source}_search", label, detail=query) as call:
        cached = _find_cached(source, query)
        if cached:
            call.result = f"命中本地缓存 {len(cached)} 条"
            return cached
        items = fetch(query)
        call.result = f"接口返回 {len(items)} 条"
        return [_persist(source, item, query) for item in items]


def _find_cached(source: str, query: str) -> list[ExternalResource]:
    rows = resource_service.list_resources(source=source, limit=_CACHE_SCAN_LIMIT)
    hits = [row for row in rows if query in row["metadata"].get("search_queries", [])]
    return [_row_to_external_resource(row) for row in hits]


def _row_to_external_resource(row: dict) -> ExternalResource:
    prefix = _RESOURCE_ID_PREFIX.get(row["source"], row["source"])
    return ExternalResource(
        resource_id=f"{prefix}-{row['source_id']}",
        title=row["title"] or "（无标题）",
        type=row["resource_type"],
        source=_DISPLAY_SOURCE.get(row["source"], row["source"]),
        url=row["url"],
        summary=row["description"] or "（没有简介）",
    )


def _persist(source: str, item: CacheableItem, query: str) -> ExternalResource:
    try:
        resource_service.create_resource(ResourceCreate(
            source=source,
            source_id=item.source_id,
            resource_type=item.resource.type,
            url=item.resource.url,
            title=item.resource.title,
            author=item.author,
            description=item.resource.summary,
            content=item.content,
            metadata=item.metadata,
        ))
    except resource_service.ResourceConflictError:
        # 上次搜别的关键词时已经存过这条数据：只补上这次命中的搜索词，不重复写整行。
        _merge_query_tag(source, item.source_id, item.resource.url, query)
    return item.resource


def _merge_query_tag(source: str, source_id: str, url: str, query: str) -> None:
    existing = next(
        (row for row in resource_service.list_resources(source=source, limit=_CACHE_SCAN_LIMIT)
         if row["source_id"] == source_id or row["url"] == url),
        None,
    )
    if existing is None:
        return
    queries = set(existing["metadata"].get("search_queries", []))
    if query in queries:
        return
    queries.add(query)
    merged_metadata = {**existing["metadata"], "search_queries": sorted(queries)}
    resource_service.update_resource(existing["id"], ResourceUpdate(metadata=merged_metadata))

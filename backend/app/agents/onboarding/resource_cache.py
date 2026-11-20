"""外部资源的本地缓存层：优先查 resources 表，没有命中才真正调用 Apify（省钱，按量计费）。

数据库访问全部复用 backend/app/services/resources.py 提供的 CRUD（teammate 实现），
这里只做两件事：按关键词匹配本地缓存、把新抓到的结果写回去并在重复命中时合并搜索词标签，
不重复定义任何 SQL 或表结构。
"""
from app.agents.onboarding import apify_xhs
from app.schemas.onboarding import ExternalResource
from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.services import resources as resource_service

_SOURCE = "xiaohongshu"
_CACHE_SCAN_LIMIT = 100  # resources 表 CRUD 的 limit 上限就是 100；Apify 预算很小，线性扫描足够


def search_xiaohongshu_cached(query: str) -> list[ExternalResource]:
    """先查本地缓存；命中就直接返回、不花钱。没有命中才真正调用 Apify，并把结果写回缓存。"""
    cached = _find_cached(query)
    if cached:
        return cached
    raw_items = apify_xhs.fetch_notes_raw(query)
    return [_persist(item, query) for item in raw_items]


def _find_cached(query: str) -> list[ExternalResource]:
    rows = resource_service.list_resources(source=_SOURCE, limit=_CACHE_SCAN_LIMIT)
    hits = [row for row in rows if query in row["metadata"].get("search_queries", [])]
    return [_row_to_external_resource(row) for row in hits]


def _row_to_external_resource(row: dict) -> ExternalResource:
    return ExternalResource(
        resource_id=f"xhs-{row['source_id']}",
        title=row["title"] or "（无标题笔记）",
        type=row["resource_type"],
        source="小红书",
        url=row["url"],
        summary=row["description"] or "（该笔记没有正文内容）",
    )


def _persist(item: dict, query: str) -> ExternalResource:
    resource = apify_xhs.to_external_resource(item)
    note_id = item["noteId"]
    metadata = apify_xhs.build_resource_metadata(item, query)
    try:
        resource_service.create_resource(ResourceCreate(
            source=_SOURCE,
            source_id=note_id,
            resource_type=resource.type,
            url=resource.url,
            title=resource.title,
            author=item.get("authorName"),
            description=resource.summary,
            content=(item.get("text") or None),
            metadata=metadata,
            fetched_at=apify_xhs.now_utc(),
        ))
    except resource_service.ResourceConflictError:
        # 上次搜别的关键词时已经存过这条笔记：只补上这次命中的搜索词，不重复写整行。
        _merge_query_tag(note_id, resource.url, query)
    return resource


def _merge_query_tag(source_id: str, url: str, query: str) -> None:
    existing = next(
        (row for row in resource_service.list_resources(source=_SOURCE, limit=_CACHE_SCAN_LIMIT)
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

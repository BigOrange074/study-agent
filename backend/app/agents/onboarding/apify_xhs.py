"""Apify 小红书 (rednote) 爬虫客户端，用官方 apify-client SDK 调用 vulnv/xiaohongshu-scraper。

成本提示：这是第三方付费服务。单次调用通过 `max_total_charge_usd` 设置硬性费用上限，由
Apify 在超出时自动停止（不是我们自己估算）；实测该 actor 对免费计划账号也会返回真实数据
（受免费计划每日结果数限制），不像之前试过的 memo23 那个 actor 对免费计划固定返回空结果。
不要在自动化测试或默认配置里调用它——测试和默认的 EXTERNAL_RETRIEVAL_PROVIDER 都是 mock。
"""
from decimal import Decimal

from app.agents.onboarding.external_errors import ExternalRetrievalError
from app.config import get_apify_settings
from app.schemas.onboarding import ExternalResource


class ApifyError(ExternalRetrievalError):
    """调用 Apify actor 失败、超预算，或返回了无法解析的数据。"""


def fetch_notes_raw(query: str) -> list[dict]:
    """按关键词搜索小红书笔记，返回原始 dataset items（已过滤掉缺字段的脏数据）。
    每次调用都可能真实花钱，调用方（resource_cache）负责先查本地缓存，不要绕过它直接调这里。"""
    from apify_client import ApifyClient
    from apify_client.errors import ApifyClientError

    settings = get_apify_settings()
    if not settings["api_token"]:
        raise ApifyError("APIFY_API_TOKEN 未设置：请在 backend/.env 中配置")

    client = ApifyClient(settings["api_token"])
    try:
        run = client.actor(settings["xhs_actor_id"]).call(
            run_input={"keywords": [query]},
            max_total_charge_usd=Decimal(settings["max_total_charge_usd"]),
        )
    except ApifyClientError as error:
        raise ApifyError(f"调用 Apify 小红书 actor 失败: {error}") from error
    if run is None:
        raise ApifyError("Apify 没有返回 run 信息（可能超时、被取消，或预算不足以启动）")

    items = list(client.dataset(run.default_dataset_id).iterate_items())
    return [item for item in items if item.get("note_id") and item.get("note_url")]


def to_external_resource(item: dict) -> ExternalResource:
    """把一条 Apify 原始笔记数据，映射成展示给用户的 ExternalResource（事实字段，不含点评）。"""
    note_id = item["note_id"]
    desc = (item.get("desc") or "").strip()
    author = item.get("author_nickname")
    blurb = desc[:200] if desc else "（该笔记没有正文内容）"
    summary = f"作者: {author}；{blurb}" if author else blurb
    is_video = bool(item.get("video_url")) or item.get("note_type") == "video"
    return ExternalResource(
        resource_id=f"xhs-{note_id}",
        title=item.get("title") or "（无标题笔记）",
        type="video" if is_video else "note",
        source="小红书",
        url=item["note_url"],
        summary=summary,
    )


def build_resource_metadata(item: dict, query: str) -> dict:
    """生成写入 resources 表 metadata 字段的内容：标记来源渠道、命中过的搜索词和几个互动指标。"""
    return {
        "channel": "apify_xhs",
        "search_queries": [query],
        "liked_count": item.get("liked_count"),
        "comments_count": item.get("comments_count"),
        "hashtags": item.get("hashtags"),
    }


def fetch(query: str):
    """适配 resource_cache.search_with_cache 需要的签名：query -> list[CacheableItem]。"""
    from app.agents.onboarding.resource_cache import CacheableItem

    items = fetch_notes_raw(query)
    return [
        CacheableItem(
            source_id=item["note_id"],
            resource=to_external_resource(item),
            author=item.get("author_nickname"),
            content=(item.get("desc") or None),
            metadata=build_resource_metadata(item, query),
        )
        for item in items
    ]

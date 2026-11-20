"""Apify 小红书 (rednote) 爬虫客户端：外部资源检索的一个真实数据源（memo23/xiaohongshu-all-in-one-scraper）。

成本提示：这是按量计费的第三方服务（每 1000 条搜索笔记 $3、每次 run 启动费 $0.005 等），
不是免费的 mock。每次调用都通过 `maxTotalChargeUsd` 设置了硬性费用上限，由 Apify
在超出时自动停止；但不要在自动化测试或默认配置里调用它——测试和默认的
EXTERNAL_RETRIEVAL_PROVIDER 都应该是 mock。
"""
from datetime import datetime, timezone

import requests

from app.config import get_apify_settings
from app.schemas.onboarding import ExternalResource

_ACTOR_ID_SEPARATOR = "~"  # Apify REST 接口用 ~ 代替 actor id 里的 /
_RUN_SYNC_TIMEOUT_SECONDS = 180  # Apify 该接口本身有 300s 的硬性超时


class ApifyError(RuntimeError):
    """Apify 调用失败、超预算，或返回了无法解析的数据。"""


def fetch_notes_raw(query: str) -> list[dict]:
    """按关键词调用 Apify 小红书 actor，返回原始 dataset items（已过滤掉没有 noteId/url 的脏数据）。
    每次调用都真实花钱，调用方（resource_cache）负责先查本地缓存，不要绕过它直接调这里。"""
    settings = get_apify_settings()
    if not settings["api_token"]:
        raise ApifyError("APIFY_API_TOKEN 未设置：请在 backend/.env 中配置")

    actor_path = settings["xhs_actor_id"].replace("/", _ACTOR_ID_SEPARATOR)
    max_results = max(5, int(settings["max_results_per_keyword"]))  # 该 actor 要求至少为 5
    payload = {
        "keywords": [query],
        "maxResultsPerKeyword": max_results,
        "maxItems": max_results,
        "searchNoteType": "all",
        "searchSort": "general",
    }
    params = {
        "token": settings["api_token"],
        "maxTotalChargeUsd": settings["max_total_charge_usd"],
    }
    try:
        response = requests.post(
            f"https://api.apify.com/v2/actors/{actor_path}/run-sync-get-dataset-items",
            params=params,
            json=payload,
            timeout=_RUN_SYNC_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        items = response.json()
    except requests.RequestException as error:
        raise ApifyError(f"调用 Apify 小红书 actor 失败: {error}") from error
    except ValueError as error:  # JSON 解析失败
        raise ApifyError(f"Apify 返回了无法解析的数据: {error}") from error

    return [item for item in items if item.get("noteId") and item.get("url")]


def to_external_resource(item: dict) -> ExternalResource:
    """把一条 Apify 原始笔记数据，映射成展示给用户的 ExternalResource（事实字段，不含点评）。"""
    note_id = item["noteId"]
    text = (item.get("text") or "").strip()
    author = item.get("authorName")
    blurb = text[:200] if text else "（该笔记没有正文内容）"
    summary = f"作者: {author}；{blurb}" if author else blurb
    return ExternalResource(
        resource_id=f"xhs-{note_id}",
        title=item.get("title") or "（无标题笔记）",
        type="video" if item.get("videoUrl") else "note",
        source="小红书",
        url=item["url"],
        summary=summary,
    )


def build_resource_metadata(item: dict, query: str) -> dict:
    """生成写入 resources 表 metadata 字段的内容：标记来源渠道、命中过的搜索词和几个互动指标。"""
    return {
        "channel": "apify_xhs",
        "search_queries": [query],
        "likes": item.get("likes"),
        "comments": item.get("comments"),
        "hashtags": item.get("hashtags"),
    }


def now_utc() -> datetime:
    return datetime.now(timezone.utc)

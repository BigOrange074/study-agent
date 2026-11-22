"""YouTube Data API v3 客户端：外部资源检索的另一个真实渠道，用关键词搜索视频。

免费配额按"单位"计费（不是金钱）：search.list 每次调用固定消耗 100 单位，每个项目每天
默认 10,000 单位配额，所以每天大约能搜 100 次。这里用 requests 直接调用官方 REST 接口，
不额外引入 google-api-python-client 这种重量级依赖。
"""
import html

import requests

from app.agents.onboarding.external_errors import ExternalRetrievalError
from app.config import get_youtube_settings
from app.schemas.onboarding import ExternalResource

_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
_REQUEST_TIMEOUT_SECONDS = 30


class YoutubeError(ExternalRetrievalError):
    """调用 YouTube Data API 失败、配额用尽，或返回了无法解析的数据。"""


def fetch_videos_raw(query: str) -> list[dict]:
    """按关键词搜索视频，返回原始 search.list 结果（已过滤掉缺字段的脏数据）。
    每次调用都会消耗项目的每日配额，调用方（resource_cache）负责先查本地缓存。"""
    settings = get_youtube_settings()
    if not settings["api_key"]:
        raise YoutubeError("YOUTUBE_API_KEY 未设置：请在 backend/.env 中配置")

    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": max(1, int(settings["max_results"])),
        "key": settings["api_key"],
    }
    try:
        response = requests.get(_SEARCH_URL, params=params, timeout=_REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as error:
        raise YoutubeError(f"调用 YouTube Data API 失败: {error}") from error
    except ValueError as error:  # JSON 解析失败
        raise YoutubeError(f"YouTube Data API 返回了无法解析的数据: {error}") from error

    items = data.get("items", [])
    return [item for item in items if item.get("id", {}).get("videoId")]


def to_external_resource(item: dict) -> ExternalResource:
    """把一条 YouTube search.list 结果，映射成展示给用户的 ExternalResource（事实字段）。"""
    video_id = item["id"]["videoId"]
    snippet = item.get("snippet", {})
    # search.list 返回的 title / description / channelTitle 都是 HTML 转义过的（如 &#39;、&amp;），先还原。
    description = html.unescape(snippet.get("description") or "").strip()
    channel = html.unescape(snippet.get("channelTitle") or "") or None
    blurb = description[:200] if description else "（该视频没有简介）"
    summary = f"频道: {channel}；{blurb}" if channel else blurb
    return ExternalResource(
        resource_id=f"yt-{video_id}",
        title=html.unescape(snippet.get("title") or "") or "（无标题视频）",
        type="video",
        source="YouTube",
        url=f"https://www.youtube.com/watch?v={video_id}",
        summary=summary,
    )


def build_resource_metadata(item: dict, query: str) -> dict:
    """生成写入 resources 表 metadata 字段的内容：标记来源渠道和命中过的搜索词。"""
    snippet = item.get("snippet", {})
    return {
        "channel": "youtube",
        "search_queries": [query],
        "channel_title": snippet.get("channelTitle"),
        "published_at": snippet.get("publishedAt"),
    }


def fetch(query: str):
    """适配 resource_cache.search_with_cache 需要的签名：query -> list[CacheableItem]。"""
    from app.agents.onboarding.resource_cache import CacheableItem

    items = fetch_videos_raw(query)
    return [
        CacheableItem(
            source_id=item["id"]["videoId"],
            resource=to_external_resource(item),
            author=item.get("snippet", {}).get("channelTitle"),
            content=None,
            metadata=build_resource_metadata(item, query),
        )
        for item in items
    ]

"""使用本机 Chrome 抓取小红书搜索结果和笔记正文。

这个 provider 不调用 Apify 或其他付费接口。浏览器访问小红书正常网页，并复用一个独立的
持久化 profile 保存登录态；页面已经发出的搜索/详情响应优先作为结构化数据源，DOM 只作为
兜底。实现不会处理验证码、绕过登录或主动提高访问频率，遇到验证页会停止并提示用户手动登录。
"""
from __future__ import annotations

import argparse
import json
import re
import threading
from pathlib import Path
from time import sleep
from urllib.parse import urlencode, urljoin, urlparse

from app.agents.onboarding.external_errors import ExternalRetrievalError
from app.config import get_local_xhs_settings
from app.schemas.onboarding import ExternalResource


class LocalXhsError(ExternalRetrievalError):
    """本机浏览器不可用、小红书要求验证，或页面结构无法解析。"""


_BASE_URL = "https://www.xiaohongshu.com"
_SEARCH_URL = _BASE_URL + "/search_result"
_NOTE_ID_RE = re.compile(r"/(?:explore|search_result|discovery/item)/([0-9A-Za-z]+)")
_CRAWL_LOCK = threading.Lock()
_BLOCK_MARKERS = (
    "登录后查看搜索结果",
    "安全验证",
    "访问频繁",
    "操作频繁",
    "请完成验证",
    "网络异常，请稍后重试",
)


def _note_id_from_url(url: str) -> str | None:
    match = _NOTE_ID_RE.search(urlparse(url).path)
    return match.group(1) if match else None


def _note_url(note_id: str, xsec_token: str | None = None) -> str:
    url = f"{_BASE_URL}/explore/{note_id}"
    if xsec_token:
        url += "?" + urlencode({"xsec_token": xsec_token, "xsec_source": "pc_search"})
    return url


def _first(mapping: dict, *keys: str):
    for key in keys:
        value = mapping.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _payload_item_to_note(item: dict) -> dict | None:
    card = item.get("note_card") if isinstance(item.get("note_card"), dict) else item
    note_id = _first(item, "id", "note_id", "noteId") or _first(card, "note_id", "noteId", "id")
    if not note_id:
        return None
    note_id = str(note_id)
    user = card.get("user") if isinstance(card.get("user"), dict) else {}
    interact = card.get("interact_info") if isinstance(card.get("interact_info"), dict) else {}
    tags = card.get("tag_list") if isinstance(card.get("tag_list"), list) else []
    hashtags = []
    for tag in tags:
        if isinstance(tag, dict):
            name = _first(tag, "name", "tag_name", "title")
        else:
            name = str(tag)
        if name:
            hashtags.append(str(name).lstrip("#"))
    token = _first(item, "xsec_token", "xsecToken") or _first(card, "xsec_token", "xsecToken")
    raw_url = _first(item, "note_url", "url") or _first(card, "note_url", "url")
    url = urljoin(_BASE_URL, str(raw_url)) if raw_url else _note_url(note_id, str(token) if token else None)
    return {
        "note_id": note_id,
        "note_url": url,
        "title": str(_first(card, "display_title", "title") or "").strip(),
        "desc": str(_first(card, "desc", "description") or "").strip(),
        "author_nickname": _first(user, "nickname", "nick_name", "name"),
        "liked_count": _first(interact, "liked_count", "like_count"),
        "comments_count": _first(interact, "comment_count", "comments_count"),
        "collected_count": _first(interact, "collected_count", "collect_count"),
        "hashtags": hashtags,
        "note_type": str(_first(card, "type", "note_type") or "normal"),
        "xsec_token": token,
    }


def _extract_api_notes(payload) -> list[dict]:
    """从搜索/详情 API 的嵌套 JSON 中找出 note_card，兼容字段外层轻微变化。"""
    found: dict[str, dict] = {}

    def visit(node) -> None:
        if isinstance(node, list):
            for value in node:
                visit(value)
            return
        if not isinstance(node, dict):
            return
        if isinstance(node.get("note_card"), dict):
            note = _payload_item_to_note(node)
            if note:
                found[note["note_id"]] = _merge_note(found.get(note["note_id"]), note)
        elif any(key in node for key in ("note_id", "noteId")) and any(
            key in node for key in ("title", "display_title", "desc", "description")
        ):
            note = _payload_item_to_note(node)
            if note:
                found[note["note_id"]] = _merge_note(found.get(note["note_id"]), note)
        for value in node.values():
            if isinstance(value, (dict, list)):
                visit(value)

    visit(payload)
    return list(found.values())


def _merge_note(base: dict | None, extra: dict | None) -> dict:
    result = dict(base or {})
    for key, value in (extra or {}).items():
        if value not in (None, "", [], {}):
            if key == "note_url" and "xsec_token=" in result.get("note_url", "") and "xsec_token=" not in str(value):
                continue
            result[key] = value
    return result


def _capture_json(responses: list[dict]):
    def on_response(response) -> None:
        if "xiaohongshu.com/api/" not in response.url:
            return
        if not any(part in response.url for part in ("/search/notes", "/feed", "/note/")):
            return
        try:
            responses.append(response.json())
        except Exception:
            return

    return on_response


def _dom_search_notes(page) -> list[dict]:
    rows = page.locator(
        'a[href*="/explore/"], a[href*="/search_result/"], a[href*="/discovery/item/"]'
    ).evaluate_all(
        """anchors => anchors.map(a => {
          const card = a.closest('section') || a.closest('[class*="note-item"]') || a.parentElement;
          const pick = selectors => {
            for (const selector of selectors) {
              const node = card?.querySelector(selector);
              const text = node?.textContent?.trim();
              if (text) return text;
            }
            return '';
          };
          return {
            note_url: a.href,
            title: pick(['.title', '[class*="title"]']),
            author_nickname: pick(['.author .name', '.author-wrapper .name', '[class*="author"] [class*="name"]']),
            liked_count: pick(['.like-wrapper .count', '[class*="like"] [class*="count"]'])
          };
        })"""
    )
    notes = []
    for row in rows:
        url = row.get("note_url") or ""
        note_id = _note_id_from_url(url)
        if note_id and urlparse(url).hostname and urlparse(url).hostname.endswith("xiaohongshu.com"):
            notes.append({
                "note_id": note_id,
                "note_url": url,
                "title": (row.get("title") or "").strip(),
                "desc": "",
                "author_nickname": (row.get("author_nickname") or "").strip() or None,
                "liked_count": (row.get("liked_count") or "").strip() or None,
                "comments_count": None,
                "collected_count": None,
                "hashtags": [],
                "note_type": "normal",
            })
    return notes


def _dom_note_detail(page) -> dict:
    return page.locator("body").evaluate(
        """body => {
          const pick = selectors => {
            for (const selector of selectors) {
              const node = body.querySelector(selector);
              const text = node?.textContent?.trim();
              if (text) return text;
            }
            return '';
          };
          return {
            title: pick(['#detail-title', '.note-content .title', '[class*="note-content"] [class*="title"]']),
            desc: pick(['#detail-desc', '.note-content .desc', '[class*="note-content"] [class*="desc"]']),
            author_nickname: pick(['.author-container .username', '.author-wrapper .name', '[class*="author"] [class*="name"]']),
            note_type: body.querySelector('video') ? 'video' : 'normal'
          };
        }"""
    )


def _blocked_message(page) -> str | None:
    if "/login" in page.url:
        return "当前登录态已失效"
    try:
        body = page.locator("body").inner_text(timeout=3000)
    except Exception:
        return None
    marker = next((value for value in _BLOCK_MARKERS if value in body), None)
    return f"小红书页面提示“{marker}”" if marker else None


def _launch_context(playwright, settings: dict, *, headless: bool):
    profile = Path(settings["user_data_dir"])
    profile.mkdir(parents=True, exist_ok=True)
    options = {
        "headless": headless,
        "locale": "zh-CN",
        "viewport": {"width": 1280, "height": 900},
        "timeout": settings["timeout_ms"],
    }
    if settings["browser_channel"]:
        options["channel"] = settings["browser_channel"]
    return playwright.chromium.launch_persistent_context(str(profile), **options)


def fetch_notes_raw(query: str, *, headless: bool | None = None) -> list[dict]:
    """搜索关键词并抓取少量笔记正文，返回与 Apify 适配器相近的规范化字典。"""
    query = query.strip()
    if not query:
        return []
    settings = get_local_xhs_settings()
    headless = settings["headless"] if headless is None else headless
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise LocalXhsError(
            "缺少 Playwright。请先执行 `uv sync --project backend`，再重启后端。"
        ) from error

    with _CRAWL_LOCK:
        try:
            with sync_playwright() as playwright:
                context = _launch_context(playwright, settings, headless=headless)
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    captured: list[dict] = []
                    page.on("response", _capture_json(captured))
                    search_url = _SEARCH_URL + "?" + urlencode(
                        {"keyword": query, "source": "web_search_result_notes"}
                    )
                    page.goto(search_url, wait_until="domcontentloaded", timeout=settings["timeout_ms"])
                    page.wait_for_timeout(settings["delay_ms"])
                    for _ in range(settings["scrolls"]):
                        page.mouse.wheel(0, 1100)
                        page.wait_for_timeout(settings["delay_ms"])

                    notes: dict[str, dict] = {}
                    for payload in captured:
                        for note in _extract_api_notes(payload):
                            notes[note["note_id"]] = _merge_note(notes.get(note["note_id"]), note)
                    if not notes:
                        for note in _dom_search_notes(page):
                            notes[note["note_id"]] = _merge_note(notes.get(note["note_id"]), note)
                    if not notes:
                        blocked = _blocked_message(page)
                        if blocked:
                            raise LocalXhsError(
                                f"{blocked}。请运行本地登录命令完成登录后重试。"
                            )
                        return []

                    result = []
                    for candidate in list(notes.values())[: settings["max_results"]]:
                        result.append(_fetch_detail(context, candidate, settings))
                        sleep(settings["request_interval_seconds"])
                    if result and not any((note.get("desc") or "").strip() for note in result):
                        raise LocalXhsError(
                            "搜索结果可以看到，但没有抓取到任何笔记正文。请运行本地登录命令，"
                            "确认详情页可正常打开后重试。"
                        )
                    return result
                finally:
                    context.close()
        except LocalXhsError:
            raise
        except (PlaywrightTimeoutError, PlaywrightError) as error:
            raise LocalXhsError(
                "本机 Chrome 抓取失败。请确认网络可访问小红书，并运行登录命令检查登录状态。"
            ) from error


def _fetch_detail(context, candidate: dict, settings: dict) -> dict:
    page = context.new_page()
    captured: list[dict] = []
    page.on("response", _capture_json(captured))
    try:
        page.goto(candidate["note_url"], wait_until="domcontentloaded", timeout=settings["timeout_ms"])
        page.wait_for_timeout(settings["delay_ms"])
        detail = dict(candidate)
        for payload in captured:
            for note in _extract_api_notes(payload):
                if note["note_id"] == candidate["note_id"]:
                    detail = _merge_note(detail, note)
        detail = _merge_note(detail, _dom_note_detail(page))
        detail["desc"] = (detail.get("desc") or "")[: settings["max_content_chars"]]
        detail["note_url"] = page.url if _note_id_from_url(page.url) else candidate["note_url"]
        return detail
    except Exception:
        # 单条详情失败时保留搜索结果，不让一条失效笔记拖垮整个规划。
        return candidate
    finally:
        page.close()


def to_external_resource(item: dict) -> ExternalResource:
    desc = (item.get("desc") or "").strip()
    author = item.get("author_nickname")
    # RecommenderAgent 只读取 ExternalResource.summary，所以这里保留足够正文供规划判断；
    # resources 表的 content 仍会保存配置上限内的更完整正文。
    blurb = desc[:1200] if desc else "（该笔记暂未抓取到正文，可打开原链接查看）"
    summary = f"作者: {author}；{blurb}" if author else blurb
    return ExternalResource(
        resource_id=f"xhs-{item['note_id']}",
        title=item.get("title") or (desc[:36] if desc else "（无标题笔记）"),
        type="video" if item.get("note_type") == "video" else "note",
        source="小红书",
        url=item["note_url"],
        summary=summary,
    )


def build_resource_metadata(item: dict, query: str) -> dict:
    return {
        "channel": "local_xhs",
        "search_queries": [query],
        "liked_count": item.get("liked_count"),
        "comments_count": item.get("comments_count"),
        "collected_count": item.get("collected_count"),
        "hashtags": item.get("hashtags") or [],
    }


def fetch(query: str):
    from app.agents.onboarding.resource_cache import CacheableItem

    return [
        CacheableItem(
            source_id=item["note_id"],
            resource=to_external_resource(item),
            author=item.get("author_nickname"),
            content=(item.get("desc") or None),
            metadata=build_resource_metadata(item, query),
        )
        for item in fetch_notes_raw(query)
    ]


def login() -> None:
    """打开独立 Chrome profile，由用户手动登录；不读取或打印 Cookie。"""
    settings = get_local_xhs_settings()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise LocalXhsError("缺少 Playwright，请先执行 `uv sync --project backend`。") from error
    try:
        with _CRAWL_LOCK, sync_playwright() as playwright:
            context = _launch_context(playwright, settings, headless=False)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(_BASE_URL, wait_until="domcontentloaded", timeout=settings["timeout_ms"])
                input("请在打开的 Chrome 窗口中完成小红书登录，确认首页可正常浏览后按 Enter 保存登录态…")
            finally:
                context.close()
    except LocalXhsError:
        raise
    except Exception as error:
        raise LocalXhsError("无法打开本机 Chrome，请确认 Chrome 已安装且没有占用该自动化 profile。") from error


def _main() -> None:
    parser = argparse.ArgumentParser(description="本地小红书抓取器")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="打开独立 Chrome profile 手动登录")
    search = sub.add_parser("search", help="测试关键词搜索")
    search.add_argument("query")
    search.add_argument("--headed", action="store_true", help="显示浏览器窗口，便于排查登录/验证")
    args = parser.parse_args()
    if args.command == "login":
        login()
    else:
        print(json.dumps(fetch_notes_raw(args.query, headless=not args.headed), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()

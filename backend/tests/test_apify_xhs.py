"""apify_xhs / resource_cache 的测试：全部用假数据和 mock，不发真实 HTTP 请求，不花钱。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.agents.onboarding import apify_xhs
from app.agents.onboarding.retrieval import search_external_resources
from app.db import init_database

_RAW_ITEM_A = {
    "noteId": "note-1", "url": "https://www.xiaohongshu.com/note-1",
    "title": "Python 入门避坑指南", "text": "从零开始学 Python 的一些经验分享",
    "authorName": "小明学编程", "likes": 100, "comments": 10, "hashtags": ["Python", "编程"],
}
_RAW_ITEM_B = {
    "noteId": "note-2", "url": "https://www.xiaohongshu.com/note-2",
    "title": "Python 数据分析笔记", "text": "pandas 和 numpy 的常用操作",
    "authorName": "数据阿杰", "videoUrl": "https://example.com/v.mp4",
}


class ApifyXhsClientTests(unittest.TestCase):
    def test_missing_token_raises(self):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": ""}):
            with self.assertRaises(apify_xhs.ApifyError):
                apify_xhs.fetch_notes_raw("Python")

    def test_to_external_resource_maps_note_and_video(self):
        note = apify_xhs.to_external_resource(_RAW_ITEM_A)
        self.assertEqual(note.resource_id, "xhs-note-1")
        self.assertEqual(note.type, "note")
        self.assertEqual(note.source, "小红书")
        self.assertIn("小明学编程", note.summary)

        video = apify_xhs.to_external_resource(_RAW_ITEM_B)
        self.assertEqual(video.type, "video")

    def test_http_error_wrapped_as_apify_error(self):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": "fake-token"}):
            with patch("app.agents.onboarding.apify_xhs.requests.post") as mock_post:
                mock_post.return_value = MagicMock(
                    raise_for_status=MagicMock(side_effect=apify_xhs.requests.RequestException("boom"))
                )
                with self.assertRaises(apify_xhs.ApifyError):
                    apify_xhs.fetch_notes_raw("Python")


class ResourceCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.env = patch.dict(os.environ, {
            "DATABASE_PATH": str(Path(self.directory.name) / "cache.db"),
            "APIFY_API_TOKEN": "fake-token",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        init_database()

    def test_second_search_hits_cache_and_skips_apify_call(self):
        from app.agents.onboarding import resource_cache

        with patch("app.agents.onboarding.apify_xhs.fetch_notes_raw", return_value=[_RAW_ITEM_A]) as mock_fetch:
            first = resource_cache.search_xiaohongshu_cached("学 Python")
            second = resource_cache.search_xiaohongshu_cached("学 Python")

        mock_fetch.assert_called_once()  # 第二次应该直接命中本地缓存，不再调用 Apify
        self.assertEqual([r.resource_id for r in first], [r.resource_id for r in second])
        self.assertEqual(first[0].url, _RAW_ITEM_A["url"])

    def test_same_note_hit_by_two_queries_merges_tags_without_duplicate_rows(self):
        from app.agents.onboarding import resource_cache
        from app.services.resources import list_resources

        with patch("app.agents.onboarding.apify_xhs.fetch_notes_raw", return_value=[_RAW_ITEM_A]):
            resource_cache.search_xiaohongshu_cached("Python 入门")
        with patch("app.agents.onboarding.apify_xhs.fetch_notes_raw", return_value=[_RAW_ITEM_A]):
            resource_cache.search_xiaohongshu_cached("编程 避坑")

        rows = list_resources(source="xiaohongshu")
        self.assertEqual(len(rows), 1)  # 同一条笔记不会被存成两行
        self.assertEqual(
            set(rows[0]["metadata"]["search_queries"]), {"Python 入门", "编程 避坑"},
        )


class RetrievalDispatchTests(unittest.TestCase):
    def test_default_provider_is_mock(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": ""}):
            results = search_external_resources("学 Python")
        self.assertEqual(len(results), 3)  # mock 固定返回 3 个模板

    def test_apify_xhs_provider_delegates_to_resource_cache(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "apify_xhs"}):
            with patch(
                "app.agents.onboarding.resource_cache.search_xiaohongshu_cached",
                return_value=[apify_xhs.to_external_resource(_RAW_ITEM_A)],
            ) as mock_cached:
                results = search_external_resources("学 Python")
        mock_cached.assert_called_once_with("学 Python")
        self.assertEqual(results[0].resource_id, "xhs-note-1")


if __name__ == "__main__":
    unittest.main()

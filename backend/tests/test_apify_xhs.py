"""apify_xhs 客户端的测试：全部用假数据打桩 apify_client.ApifyClient，不发真实网络请求，不花钱。"""
import os
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from app.agents.onboarding import apify_xhs

_RAW_ITEM = {
    "note_id": "note-1", "note_url": "https://www.xiaohongshu.com/explore/note-1",
    "title": "Python 入门避坑指南", "desc": "从零开始学 Python 的一些经验分享",
    "author_nickname": "小明学编程", "liked_count": 100, "comments_count": 10,
    "hashtags": ["Python", "编程"], "note_type": "image",
}
_RAW_VIDEO_ITEM = {**_RAW_ITEM, "note_id": "note-2", "video_url": "https://example.com/v.mp4", "note_type": "video"}


class ApifyXhsClientTests(unittest.TestCase):
    def test_missing_token_raises(self):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": ""}):
            with self.assertRaises(apify_xhs.ApifyError):
                apify_xhs.fetch_notes_raw("Python")

    def test_to_external_resource_maps_note_and_video(self):
        note = apify_xhs.to_external_resource(_RAW_ITEM)
        self.assertEqual(note.resource_id, "xhs-note-1")
        self.assertEqual(note.type, "note")
        self.assertEqual(note.source, "小红书")
        self.assertIn("小明学编程", note.summary)

        video = apify_xhs.to_external_resource(_RAW_VIDEO_ITEM)
        self.assertEqual(video.type, "video")

    def test_fetch_notes_raw_calls_actor_and_filters_bad_items(self):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": "fake-token"}):
            mock_run = MagicMock(default_dataset_id="ds-1")
            mock_client = MagicMock()
            mock_client.actor.return_value.call.return_value = mock_run
            mock_client.dataset.return_value.iterate_items.return_value = iter([
                _RAW_ITEM, {"note_id": None, "note_url": "x"},  # 第二条缺字段，应被过滤
            ])
            with patch("apify_client.ApifyClient", return_value=mock_client):
                items = apify_xhs.fetch_notes_raw("Python")
        self.assertEqual(len(items), 1)
        mock_client.actor.return_value.call.assert_called_once()
        _, kwargs = mock_client.actor.return_value.call.call_args
        self.assertEqual(kwargs["run_input"], {"keywords": ["Python"]})
        self.assertEqual(kwargs["max_total_charge_usd"], Decimal("0.2"))

    def test_apify_client_error_wrapped(self):
        from apify_client.errors import ApifyClientError

        with patch.dict(os.environ, {"APIFY_API_TOKEN": "fake-token"}):
            mock_client = MagicMock()
            mock_client.actor.return_value.call.side_effect = ApifyClientError("boom")
            with patch("apify_client.ApifyClient", return_value=mock_client):
                with self.assertRaises(apify_xhs.ApifyError):
                    apify_xhs.fetch_notes_raw("Python")

    def test_none_run_raises(self):
        with patch.dict(os.environ, {"APIFY_API_TOKEN": "fake-token"}):
            mock_client = MagicMock()
            mock_client.actor.return_value.call.return_value = None
            with patch("apify_client.ApifyClient", return_value=mock_client):
                with self.assertRaises(apify_xhs.ApifyError):
                    apify_xhs.fetch_notes_raw("Python")

    def test_fetch_adapts_to_cacheable_items(self):
        with patch("app.agents.onboarding.apify_xhs.fetch_notes_raw", return_value=[_RAW_ITEM]):
            items = apify_xhs.fetch("Python")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "note-1")
        self.assertEqual(items[0].resource.resource_id, "xhs-note-1")
        self.assertEqual(items[0].metadata["search_queries"], ["Python"])


if __name__ == "__main__":
    unittest.main()

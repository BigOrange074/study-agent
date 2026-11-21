"""youtube.py 的测试：全部打桩 requests.get，不发真实网络请求，不消耗配额。"""
import os
import unittest
from unittest.mock import MagicMock, patch

from app.agents.onboarding import youtube

_RAW_ITEM = {
    "id": {"videoId": "vid-1"},
    "snippet": {
        "title": "Python 入门教程", "description": "从零开始学 Python 的实战视频",
        "channelTitle": "编程频道", "publishedAt": "2026-01-01T00:00:00Z",
    },
}


def _mock_response(payload, status_ok=True):
    response = MagicMock()
    response.json.return_value = payload
    if not status_ok:
        response.raise_for_status.side_effect = youtube.requests.HTTPError("boom")
    return response


class YoutubeClientTests(unittest.TestCase):
    def test_missing_key_raises(self):
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}):
            with self.assertRaises(youtube.YoutubeError):
                youtube.fetch_videos_raw("Python")

    def test_to_external_resource_maps_fields(self):
        resource = youtube.to_external_resource(_RAW_ITEM)
        self.assertEqual(resource.resource_id, "yt-vid-1")
        self.assertEqual(resource.type, "video")
        self.assertEqual(resource.source, "YouTube")
        self.assertEqual(resource.url, "https://www.youtube.com/watch?v=vid-1")
        self.assertIn("编程频道", resource.summary)

    def test_fetch_videos_raw_filters_bad_items(self):
        payload = {"items": [_RAW_ITEM, {"id": {}, "snippet": {}}]}
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "fake-key"}):
            with patch("app.agents.onboarding.youtube.requests.get", return_value=_mock_response(payload)) as mock_get:
                items = youtube.fetch_videos_raw("Python")
        self.assertEqual(len(items), 1)
        _, kwargs = mock_get.call_args
        self.assertEqual(kwargs["params"]["q"], "Python")
        self.assertEqual(kwargs["params"]["type"], "video")

    def test_http_error_wrapped(self):
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "fake-key"}):
            with patch("app.agents.onboarding.youtube.requests.get", return_value=_mock_response({}, status_ok=False)):
                with self.assertRaises(youtube.YoutubeError):
                    youtube.fetch_videos_raw("Python")

    def test_fetch_adapts_to_cacheable_items(self):
        with patch("app.agents.onboarding.youtube.fetch_videos_raw", return_value=[_RAW_ITEM]):
            items = youtube.fetch("Python")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "vid-1")
        self.assertEqual(items[0].resource.resource_id, "yt-vid-1")
        self.assertEqual(items[0].metadata["search_queries"], ["Python"])


if __name__ == "__main__":
    unittest.main()

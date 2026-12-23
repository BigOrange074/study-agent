"""retrieval.search_external_resources 按 EXTERNAL_RETRIEVAL_PROVIDER 分发的测试：
全部打桩各渠道的 fetch，不发真实请求，不花钱、不耗配额。"""
import os
import unittest
from unittest.mock import patch

from app.agents.onboarding.resource_cache import CacheableItem
from app.agents.onboarding.retrieval import search_external_resources
from app.schemas.onboarding import ExternalResource


def _fake_cacheable(resource_id: str) -> CacheableItem:
    return CacheableItem(
        source_id=resource_id,
        resource=ExternalResource(resource_id=resource_id, title="t", type="note", source="s", url="https://x", summary="s"),
    )


class RetrievalDispatchTests(unittest.TestCase):
    def test_default_provider_is_mock(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": ""}):
            results = search_external_resources("学 Python")
        self.assertEqual(len(results), 3)  # mock 固定返回 3 个模板

    def test_apify_xhs_provider_delegates_to_resource_cache(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "apify_xhs"}):
            with patch("app.agents.onboarding.resource_cache.search_with_cache",
                       return_value=[_fake_cacheable("xhs-1").resource]) as mock_cached:
                results = search_external_resources("学 Python")
        mock_cached.assert_called_once()
        self.assertEqual(mock_cached.call_args.args[0], "xiaohongshu")
        self.assertEqual(results[0].resource_id, "xhs-1")

    def test_local_xhs_provider_delegates_to_resource_cache(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "local_xhs"}):
            with patch("app.agents.onboarding.resource_cache.search_with_cache",
                       return_value=[_fake_cacheable("xhs-local-1").resource]) as mock_cached:
                results = search_external_resources("学 Python")
        mock_cached.assert_called_once()
        self.assertEqual(mock_cached.call_args.args[0], "xiaohongshu")
        self.assertEqual(mock_cached.call_args.kwargs["tool_name"], "local_xhs_search")
        self.assertEqual(results[0].resource_id, "xhs-local-1")

    def test_youtube_provider_delegates_to_resource_cache(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "youtube"}):
            with patch("app.agents.onboarding.resource_cache.search_with_cache",
                       return_value=[_fake_cacheable("yt-1").resource]) as mock_cached:
                results = search_external_resources("学 Python")
        mock_cached.assert_called_once()
        self.assertEqual(mock_cached.call_args.args[0], "youtube")
        self.assertEqual(results[0].resource_id, "yt-1")

    def test_multiple_providers_are_aggregated(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "apify_xhs,youtube"}):
            with patch("app.agents.onboarding.resource_cache.search_with_cache") as mock_cached:
                mock_cached.side_effect = [[_fake_cacheable("xhs-1").resource], [_fake_cacheable("yt-1").resource]]
                results = search_external_resources("学 Python")
        self.assertEqual([r.resource_id for r in results], ["xhs-1", "yt-1"])
        self.assertEqual(mock_cached.call_count, 2)

    def test_unknown_provider_raises(self):
        with patch.dict(os.environ, {"EXTERNAL_RETRIEVAL_PROVIDER": "not_a_real_provider"}):
            with self.assertRaises(ValueError):
                search_external_resources("学 Python")


if __name__ == "__main__":
    unittest.main()

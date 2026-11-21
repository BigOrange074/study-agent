"""resource_cache.py 的通用缓存逻辑测试：用一个假的 fetch 函数，不依赖任何具体外部渠道。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.agents.onboarding.resource_cache import CacheableItem, search_with_cache
from app.db import init_database
from app.schemas.onboarding import ExternalResource


def _fake_item(source: str, source_id: str, url: str, query: str) -> CacheableItem:
    # resource_id 故意和 resource_cache 对未知 source 的回退规则（f"{source}-{source_id}"）保持
    # 一致，这样"真实调用"和"命中缓存"两条路径返回的 resource_id 才会相同。
    return CacheableItem(
        source_id=source_id,
        resource=ExternalResource(
            resource_id=f"{source}-{source_id}", title=f"标题-{source_id}", type="note",
            source="FakeSource", url=url, summary="简介",
        ),
        author="作者",
        content="正文",
        metadata={"channel": "fake", "search_queries": [query]},
    )


class ResourceCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.env = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "cache.db")})
        self.env.start()
        self.addCleanup(self.env.stop)
        init_database()

    def test_second_search_hits_cache_and_skips_fetch(self):
        fetch = MagicMock(return_value=[_fake_item("fake_source", "1", "https://example.com/1", "学 Python")])
        first = search_with_cache("fake_source", "学 Python", fetch)
        second = search_with_cache("fake_source", "学 Python", fetch)

        fetch.assert_called_once()  # 第二次应该直接命中本地缓存，不再调用 fetch
        self.assertEqual([r.resource_id for r in first], [r.resource_id for r in second])
        self.assertEqual(first[0].url, "https://example.com/1")

    def test_same_item_hit_by_two_queries_merges_tags_without_duplicate_rows(self):
        from app.services.resources import list_resources

        search_with_cache("fake_source", "Python 入门", lambda q: [_fake_item("fake_source", "1", "https://example.com/1", q)])
        search_with_cache("fake_source", "编程 避坑", lambda q: [_fake_item("fake_source", "1", "https://example.com/1", q)])

        rows = list_resources(source="fake_source")
        self.assertEqual(len(rows), 1)  # 同一条数据不会被存成两行
        self.assertEqual(set(rows[0]["metadata"]["search_queries"]), {"Python 入门", "编程 避坑"})

    def test_different_sources_do_not_collide(self):
        search_with_cache("source_a", "Python", lambda q: [_fake_item("source_a", "same-id", "https://a.com/1", q)])
        search_with_cache("source_b", "Python", lambda q: [_fake_item("source_b", "same-id", "https://b.com/1", q)])

        from app.services.resources import list_resources

        self.assertEqual(len(list_resources(source="source_a")), 1)
        self.assertEqual(len(list_resources(source="source_b")), 1)


if __name__ == "__main__":
    unittest.main()

"""本机小红书抓取器测试：只验证纯解析和适配层，不启动 Chrome、不访问网络。"""
import unittest
from unittest.mock import patch

from app.agents.onboarding import local_xhs


_SEARCH_PAYLOAD = {
    "data": {
        "items": [
            {
                "id": "abc123",
                "xsec_token": "signed-token",
                "note_card": {
                    "display_title": "Python 数据分析入门",
                    "type": "normal",
                    "user": {"nickname": "学习博主"},
                    "interact_info": {"liked_count": "1.2万", "comment_count": "88"},
                },
            }
        ]
    }
}

_DETAIL_PAYLOAD = {
    "data": {
        "items": [
            {
                "id": "abc123",
                "note_card": {
                    "title": "Python 数据分析入门",
                    "desc": "这篇笔记详细整理了 Pandas、数据清洗和可视化的学习顺序。",
                    "type": "video",
                    "user": {"nickname": "学习博主"},
                    "tag_list": [{"name": "Python"}, {"name": "数据分析"}],
                    "interact_info": {"liked_count": "12000", "collected_count": "3000"},
                },
            }
        ]
    }
}


class LocalXhsTests(unittest.TestCase):
    def test_extracts_and_merges_search_and_detail_payloads(self):
        search = local_xhs._extract_api_notes(_SEARCH_PAYLOAD)[0]
        detail = local_xhs._extract_api_notes(_DETAIL_PAYLOAD)[0]
        merged = local_xhs._merge_note(search, detail)
        self.assertEqual(merged["note_id"], "abc123")
        self.assertIn("xsec_token=signed-token", merged["note_url"])
        self.assertIn("Pandas", merged["desc"])
        self.assertEqual(merged["hashtags"], ["Python", "数据分析"])
        self.assertEqual(merged["note_type"], "video")

    def test_note_id_parsing_accepts_supported_paths(self):
        self.assertEqual(local_xhs._note_id_from_url("https://www.xiaohongshu.com/explore/abc123?x=1"), "abc123")
        self.assertEqual(local_xhs._note_id_from_url("https://www.xiaohongshu.com/search_result/xyz789"), "xyz789")
        self.assertIsNone(local_xhs._note_id_from_url("https://example.com/abc123"))

    def test_maps_note_to_external_resource_and_metadata(self):
        item = local_xhs._extract_api_notes(_DETAIL_PAYLOAD)[0]
        resource = local_xhs.to_external_resource(item)
        metadata = local_xhs.build_resource_metadata(item, "Python 数据分析")
        self.assertEqual(resource.resource_id, "xhs-abc123")
        self.assertEqual(resource.source, "小红书")
        self.assertEqual(resource.type, "video")
        self.assertIn("Pandas", resource.summary)
        self.assertEqual(metadata["channel"], "local_xhs")
        self.assertEqual(metadata["search_queries"], ["Python 数据分析"])

    def test_fetch_adapts_to_cacheable_items(self):
        raw = local_xhs._extract_api_notes(_DETAIL_PAYLOAD)
        with patch("app.agents.onboarding.local_xhs.fetch_notes_raw", return_value=raw):
            items = local_xhs.fetch("Python 数据分析")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "abc123")
        self.assertIn("Pandas", items[0].content)
        self.assertEqual(items[0].metadata["channel"], "local_xhs")

    def test_empty_query_does_not_start_browser(self):
        self.assertEqual(local_xhs.fetch_notes_raw("  "), [])


if __name__ == "__main__":
    unittest.main()

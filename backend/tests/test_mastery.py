"""跨来源统一掌握度服务（concepts / concept_mastery）的测试：名称归一化去重、
权重/连对公式、以及"调用方已在事务里"时复用同一个连接而不是另开一个。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import get_connection, init_database
from app.services import mastery


class MasteryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(self.directory.name) / "app.db")})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        init_database()

    def test_resolve_concept_creates_with_default_mastery(self):
        concept_id = mastery.resolve_concept("Dijkstra 不能处理负权边")
        row = mastery.get_mastery(concept_id)
        self.assertEqual((row["attempts"], row["errors"], row["streak"], row["weight"]), (0, 0, 0, 3))

    def test_resolve_concept_dedupes_by_normalized_name(self):
        # 大小写、首尾空白、内部多余空白都应该解析到同一个概念——这是去重规则允许的范围。
        a = mastery.resolve_concept("  Dijkstra   不能处理负权边  ")
        b = mastery.resolve_concept("dijkstra 不能处理负权边".replace("dijkstra", "Dijkstra"))
        self.assertEqual(a, b)

    def test_resolve_concept_does_not_merge_paraphrased_names(self):
        # 明确的限制：只按名称精确匹配去重，不做语义相似度匹配。
        a = mastery.resolve_concept("Dijkstra 不能处理负权边")
        b = mastery.resolve_concept("Dijkstra 算法的负权边局限")
        self.assertNotEqual(a, b)

    def test_record_attempt_wrong_answer_increases_weight(self):
        concept_id = mastery.resolve_concept("x")
        row = mastery.record_attempt(concept_id, correct=False)
        self.assertEqual((row["attempts"], row["errors"], row["streak"], row["weight"]), (1, 1, 0, 5))

    def test_record_attempt_weight_capped_at_ten(self):
        concept_id = mastery.resolve_concept("x")
        for _ in range(5):
            row = mastery.record_attempt(concept_id, correct=False)
        self.assertEqual(row["weight"], 10)

    def test_streak_of_two_correct_reduces_weight(self):
        concept_id = mastery.resolve_concept("x")
        mastery.record_attempt(concept_id, correct=False)  # weight -> 5
        mastery.record_attempt(concept_id, correct=True)  # streak 1，还不降权重
        row = mastery.record_attempt(concept_id, correct=True)  # streak 2，降权重
        self.assertEqual((row["streak"], row["weight"]), (2, 4))

    def test_weight_floor_is_one(self):
        concept_id = mastery.resolve_concept("x")
        for _ in range(10):
            row = mastery.record_attempt(concept_id, correct=True)
        self.assertEqual(row["weight"], 1)

    def test_record_attempt_with_external_connection_does_not_open_nested_transaction(self):
        # 调用方（learning.submit()）已经在自己的 BEGIN IMMEDIATE 事务里时，必须传入同一个
        # connection，而不是让 mastery 自己再开一个事务——否则同一个 sqlite 文件会互相等锁。
        concept_id = mastery.resolve_concept("x")
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = mastery.record_attempt(concept_id, correct=True, connection=connection)
            self.assertEqual(row["attempts"], 1)

    def test_get_mastery_unknown_concept_raises(self):
        with self.assertRaises(ValueError):
            mastery.get_mastery(99999)


if __name__ == "__main__":
    unittest.main()

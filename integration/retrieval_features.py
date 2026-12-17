"""Deterministic reranking and single-route failure cases."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hybrid_search
import search_cli
from backend.kb_bridge import merge_practical_hits, practical_search_query


def hit(chunk, text, score=0.5):
    return dict(id=chunk, entity=dict(chunk_id=chunk, text=text), distance=score)


class RetrievalFeatures(unittest.TestCase):
    def test_practical_search_only_adds_terms_to_matching_method_questions(self):
        question = "情绪低落时该怎么办？"
        self.assertIn("着陆", practical_search_query(question, question))
        self.assertIsNone(practical_search_query("什么是情绪低落？", "什么是情绪低落？"))
        self.assertIsNone(practical_search_query("和同学发生矛盾怎么和解？", "和同学发生矛盾怎么和解？"))
        self.assertIsNone(practical_search_query(
            "心情不好，明天学校心理咨询中心还有几个预约余号？怎么预约？", question,
        ))

    def test_practical_hits_prioritize_methods_keep_original_and_deduplicate(self):
        original = [hit("theory", "情绪的定义"), hit("first", "关注周围")]
        practical = [hit("first", "关注周围"), hit("duplicate", "关注周围。"),
                     hit("second", "放慢呼吸"), hit("third", "慢慢伸展")]
        result = merge_practical_hits(original, practical, 4, deduplicate=True)
        self.assertEqual([item["id"] for item in result], ["first", "second", "theory", "third"])

    def test_rerank_prefers_coverage_and_removes_exact_duplicates(self):
        candidates = [
            hit("one", "心理健康 研究", 0.9),
            hit("two", "宿舍 沟通 心理健康", 0.5),
            hit("three", "宿舍沟通，心理健康", 0.4),
        ]
        result = hybrid_search.rerank("宿舍 沟通 心理健康", candidates, 3)
        self.assertEqual([item["id"] for item in result], ["two", "one"])

    def test_embedding_failure_keeps_lexical_results(self):
        details = {}
        with patch.object(search_cli, "embed", side_effect=RuntimeError("unavailable")), patch.object(
            search_cli, "lexical_hits", return_value=[hit("one", "宿舍沟通")]
        ):
            results, _ = search_cli.run_search(Mock(), "宿舍", mode="hybrid", details=details, collection="test")
        self.assertEqual(results[0]["ranks"], {"bm25": 1})
        self.assertIn("已使用关键词检索", details["notice"])

    def test_lexical_failure_keeps_dense_results(self):
        client = Mock()
        client.search.return_value = [[hit("one", "宿舍沟通")]]
        details = {}
        with patch.object(search_cli, "embed", return_value=[[1.0]]), patch.object(
            search_cli, "lexical_hits", side_effect=RuntimeError("unavailable")
        ):
            results, _ = search_cli.run_search(client, "宿舍", mode="hybrid", details=details, collection="test")
        self.assertEqual(results[0]["ranks"], {"dense": 1})
        self.assertIn("已使用向量检索", details["notice"])


if __name__ == "__main__":
    unittest.main()

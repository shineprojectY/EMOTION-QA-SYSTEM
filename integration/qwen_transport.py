"""Verify transient retries and bounded fallback using synthetic HTTP responses."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qwen_qa

TEXT = "合成资料写明沟通会每周三召开。"


class QwenTransport(unittest.TestCase):
    def ask_with_transport(self, handler, diagnostics=None):
        original = qwen_qa.OpenAI

        def client_factory(**options):
            return original(**options, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

        with patch.object(qwen_qa, "OpenAI", side_effect=client_factory), patch.dict(
            "os.environ", {"DASHSCOPE_API_KEY": "test-fixture", "QWEN_BASE_URL": "https://fixture.invalid/v1", "QWEN_IP_FAMILY": ""}
        ):
            with qwen_qa.create_client() as client:
                return qwen_qa.answer_question(
                    client, "沟通会什么时候召开？", [{"entity": {"text": TEXT}}], diagnostics=diagnostics,
                )

    def test_transient_failure_recovers(self):
        attempts = []

        def handler(request):
            attempts.append(request.url.path)
            if len(attempts) == 1:
                raise httpx.ConnectError("transient test failure", request=request)
            output = {"status": "answered", "points": [{"text": "每周三召开", "source_id": 1}]}
            return httpx.Response(200, json={"choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(output)},
            }]})

        self.assertEqual(self.ask_with_transport(handler), "每周三召开[1]")
        self.assertEqual(len(attempts), 2)

    def test_persistent_failure_stops(self):
        attempts = []

        def handler(request):
            attempts.append(request.url.path)
            return httpx.Response(503, headers={"retry-after-ms": "1"}, json={"error": {"message": "test"}})

        self.assertEqual(self.ask_with_transport(handler), qwen_qa.UNAVAILABLE)
        self.assertEqual(len(attempts), 2)

    def test_invalid_output_gets_one_bounded_repair(self):
        attempts = []

        def handler(request):
            messages = json.loads(request.content)["messages"]
            attempts.append(messages)
            source_id = 9 if len(attempts) == 1 else 1
            output = {"status": "answered", "points": [{"text": "每周三召开", "source_id": source_id}]}
            return httpx.Response(200, json={"choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(output)},
            }]})

        self.assertEqual(self.ask_with_transport(handler), "每周三召开[1]")
        self.assertEqual(len(attempts), 2)
        self.assertIn("source_id", attempts[1][-1]["content"])

    def test_unavailable_reason_is_safe_and_specific(self):
        details = {}

        def handler(request):
            return httpx.Response(401, json={"error": {"message": "do not surface this detail"}})

        self.assertEqual(self.ask_with_transport(handler, details), qwen_qa.UNAVAILABLE)
        self.assertEqual(details["failure"], "authorization")
        self.assertIn("鉴权失败", qwen_qa.unavailable_notice(details["failure"]))
        self.assertNotIn("do not surface", qwen_qa.unavailable_notice(details["failure"]))

    def test_invalid_shape_remains_unavailable_after_repair(self):
        details = {}
        attempts = []

        def handler(request):
            attempts.append(request)
            return httpx.Response(200, json={"choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": "{}"},
            }]})

        self.assertEqual(self.ask_with_transport(handler, details), qwen_qa.UNAVAILABLE)
        self.assertEqual(details["failure"], "validation")
        self.assertEqual(len(attempts), 2)

    def test_timeout_is_retried_once(self):
        attempts = []
        diagnostics = {}

        def handler(request):
            attempts.append(request)
            raise httpx.ReadTimeout("fixture timeout", request=request)

        self.assertEqual(self.ask_with_transport(handler, diagnostics), qwen_qa.UNAVAILABLE)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(diagnostics["failure"], "read_timeout")

    def test_connect_timeout_is_reported_separately(self):
        diagnostics = {}

        def handler(request):
            raise httpx.ConnectTimeout("fixture timeout", request=request)

        self.assertEqual(self.ask_with_transport(handler, diagnostics), qwen_qa.UNAVAILABLE)
        self.assertEqual(diagnostics["failure"], "connect_timeout")

    def test_web_requests_reuse_one_client(self):
        from unittest.mock import Mock

        fixture = Mock()
        qwen_qa.close_service_client()
        with patch.object(qwen_qa, "create_client", return_value=fixture) as factory:
            try:
                self.assertIs(qwen_qa.get_service_client(), fixture)
                self.assertIs(qwen_qa.get_service_client(), fixture)
                factory.assert_called_once_with()
            finally:
                qwen_qa.close_service_client()
        fixture.close.assert_called_once_with()

    def test_qwen4_requests_non_thinking_schema(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(body["model"], "qwen4-max")
            self.assertEqual(body["enable_thinking"], False)
            self.assertEqual(body["response_format"]["type"], "json_schema")
            self.assertTrue(body["response_format"]["json_schema"]["strict"])
            self.assertEqual(body["max_tokens"], 768)
            return httpx.Response(200, json={"choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": '{"status": "insufficient"}'},
            }]})

        with patch.dict("os.environ", {"QWEN_MODEL": "qwen4-max"}):
            self.assertEqual(self.ask_with_transport(handler), qwen_qa.NO_ANSWER)

    def test_invalid_citation_is_rejected(self):
        result = {"status": "answered", "points": [{"text": "星期四举行", "source_id": 9}]}
        with self.assertRaises(ValueError):
            qwen_qa.parse_answer(json.dumps(result), [{"text": TEXT}])

    def test_preserves_valid_points_and_renders_own_citations(self):
        result = {"status": "answered", "points": [
            {"text": "准备好议题[88]", "source_id": 2},
            {"text": "未登记的内容", "source_id": 8},
            {"text": "每周三召开【9】", "source_id": 1},
            {"text": "每周三召开", "source_id": 1},
        ]}
        self.assertEqual(qwen_qa.parse_answer(json.dumps(result), [{"text": TEXT}, {"text": "准备好议题"}]),
                         "准备好议题[2]\n每周三召开[1]")


if __name__ == "__main__":
    unittest.main()

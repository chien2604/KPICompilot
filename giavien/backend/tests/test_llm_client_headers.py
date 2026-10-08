"""Header và giải mã SSE của trình khách OpenRouter."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ai_layer.llm_client import OpenAILLMClient


class OpenRouterHeadersTest(unittest.TestCase):
    @staticmethod
    def _settings():
        return SimpleNamespace(
            openai_model="google/gemini-3.1-flash-lite",
            openai_api_key="test-key",
            openai_base_url="https://openrouter.ai/api/v1",
            openrouter_site_url="http://localhost:5192",
            openrouter_app_name="AI KPI Copilot - UBND phường Gia Viên",
            llm_timeout_seconds=18,
            llm_max_tokens=1600,
        )

    def test_non_ascii_app_name_is_not_sent_as_http_header(self):
        with patch(
            "ai_layer.llm_client.get_settings", return_value=self._settings()
        ):
            with patch("ai_layer.llm_client.requests.Session") as session_class:
                OpenAILLMClient()

        headers = session_class.return_value.headers.update.call_args.args[0]
        self.assertEqual(headers["HTTP-Referer"], "http://localhost:5192")
        self.assertNotIn("X-Title", headers)
        for value in headers.values():
            value.encode("ascii")

    def test_stream_content_is_decoded_as_utf8(self):
        event = {
            "id": "gen-test",
            "choices": [{"delta": {"content": "CỘNG HÒA Việt Nam"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        response = MagicMock()
        response.__enter__.return_value = response
        response.iter_lines.return_value = [
            b"data: " + json.dumps(event, ensure_ascii=False).encode("utf-8"),
            b"data: [DONE]",
        ]
        session = MagicMock()
        session.post.return_value = response

        with patch(
            "ai_layer.llm_client.get_settings", return_value=self._settings()
        ), patch(
            "ai_layer.llm_client.requests.Session", return_value=session
        ):
            content = OpenAILLMClient().complete("Tạo báo cáo")

        self.assertEqual(content, "CỘNG HÒA Việt Nam")
        payload = session.post.call_args.kwargs["json"]
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["provider"]["sort"], "latency")


if __name__ == "__main__":
    unittest.main()

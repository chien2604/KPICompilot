"""Kiểm tra cặp model Voyage và định dạng payload, không gọi API thật."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai_layer.rag.embedding_client import VoyageEmbeddingClient, get_embedding_client


class VoyageEmbeddingTest(unittest.TestCase):
    def test_document_and_short_query_use_compatible_models(self):
        client = VoyageEmbeddingClient("test-key")
        response = Mock()
        response.json.side_effect = [
            {"data": [
                {"index": 1, "embedding": [0.0] * 1024},
                {"index": 0, "embedding": [1.0] * 1024},
            ]},
            {"data": [{"index": 0, "embedding": [0.5] * 1024}]},
        ]
        with patch.object(client, "_session") as session:
            session.return_value.post.return_value = response
            documents = client.embed_texts(["đoạn 1", "đoạn 2"])
            query = client.embed_query("KPI?")
        self.assertEqual(documents[0][0], 1.0)
        self.assertEqual(query[0], 0.5)
        calls = session.return_value.post.call_args_list
        self.assertEqual(calls[0].args[0], "https://openrouter.ai/api/v1/embeddings")
        self.assertEqual(calls[0].kwargs["headers"], {"Authorization": "Bearer test-key"})
        self.assertEqual(calls[0].kwargs["json"], {
            "input": ["đoạn 1", "đoạn 2"], "model": "voyageai/voyage-4",
            "input_type": "document", "dimensions": 1024,
        })
        self.assertEqual(calls[1].kwargs["json"], {
            "input": ["KPI?"], "model": "voyageai/voyage-4-lite",
            "input_type": "query", "dimensions": 1024,
        })

    def test_wrong_vector_size_is_rejected(self):
        client = VoyageEmbeddingClient("test-key")
        response = Mock()
        response.json.return_value = {"data": [{"index": 0, "embedding": [0.0]}]}
        with patch.object(client, "_session") as session:
            session.return_value.post.return_value = response
            with self.assertRaisesRegex(RuntimeError, "embedding hợp lệ"):
                client.embed_query("KPI?")

    def test_missing_key_fails_before_api_call(self):
        with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
            VoyageEmbeddingClient("")

    def test_uses_existing_openrouter_key(self):
        get_embedding_client.cache_clear()
        with patch("ai_layer.rag.embedding_client.get_settings", return_value=SimpleNamespace(
            use_real_embeddings=True, openai_api_key="openrouter-key"
        )):
            client = get_embedding_client()
        self.assertEqual(client.api_key, "openrouter-key")
        get_embedding_client.cache_clear()


if __name__ == "__main__":
    unittest.main()

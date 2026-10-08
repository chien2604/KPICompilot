"""Embedding cho tài liệu và truy vấn trong cùng không gian Voyage 4."""

import hashlib
import logging
import math
import random
import threading
from abc import ABC, abstractmethod
from functools import lru_cache
from time import perf_counter

import requests

from core.config import get_settings

INDEX_MODEL = "voyageai/voyage-4"
QUERY_MODEL = "voyageai/voyage-4-lite"
EMBEDDING_DIMENSIONS = 1024
OPENROUTER_EMBEDDINGS_URL = "https://openrouter.ai/api/v1/embeddings"
LOGGER = logging.getLogger(__name__)


class BaseEmbeddingClient(ABC):
    dimensions = EMBEDDING_DIMENSIONS
    index_model = "mock"

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Nhúng các đoạn tài liệu."""

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


class MockEmbeddingClient(BaseEmbeddingClient):
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Tạo vectơ giả lập ổn định để kiểm thử mà không gọi dịch vụ ngoài."""

        vectors = []
        for text in texts:
            seed = int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16) % (2**32)
            rng = random.Random(seed)
            vector = [rng.uniform(-1, 1) for _ in range(self.dimensions)]
            norm = math.sqrt(sum(v * v for v in vector)) or 1
            vectors.append([v / norm for v in vector])
        return vectors


class VoyageEmbeddingClient(BaseEmbeddingClient):
    index_model = INDEX_MODEL

    def __init__(self, api_key: str) -> None:
        if not api_key.strip():
            raise RuntimeError("Thiếu OPENAI_API_KEY (OpenRouter) để dùng embedding Voyage.")
        self.api_key = api_key
        # Mỗi luồng có một Session riêng để tái sử dụng kết nối HTTPS an toàn.
        self._local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            self._local.session = session
        return session

    def _embed(self, texts: list[str], model: str, input_type: str) -> list[list[float]]:
        if not texts:
            return []
        started = perf_counter()
        try:
            response = self._session().post(
                OPENROUTER_EMBEDDINGS_URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "input": texts,
                    "model": model,
                    "input_type": input_type,
                    "dimensions": self.dimensions,
                },
                timeout=(3, 8 if input_type == "query" else 90),
            )
            response.raise_for_status()
            data = response.json()["data"]
            if len(data) != len(texts):
                raise ValueError("Số embedding trả về không khớp số đầu vào.")
            ordered = sorted(data, key=lambda item: item["index"])
            if [item["index"] for item in ordered] != list(range(len(texts))):
                raise ValueError("Chỉ số embedding trả về không hợp lệ.")
            vectors = [item["embedding"] for item in ordered]
            if any(len(vector) != self.dimensions for vector in vectors):
                raise ValueError("Chiều embedding trả về không khớp pgvector(1024).")
            LOGGER.info(
                "[Embedding timing] model=%s input_type=%s batch=%d elapsed_ms=%.1f",
                model,
                input_type,
                len(texts),
                (perf_counter() - started) * 1000,
            )
            return vectors
        except requests.HTTPError as error:
            LOGGER.warning(
                "[Embedding timing] model=%s input_type=%s status=http_error "
                "elapsed_ms=%.1f",
                model,
                input_type,
                (perf_counter() - started) * 1000,
            )
            raise RuntimeError(
                f"OpenRouter embedding API trả về HTTP {error.response.status_code}."
            ) from error
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as error:
            LOGGER.warning(
                "[Embedding timing] model=%s input_type=%s status=error "
                "elapsed_ms=%.1f",
                model,
                input_type,
                (perf_counter() - started) * 1000,
            )
            raise RuntimeError("Không lấy được embedding hợp lệ từ OpenRouter API.") from error

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, INDEX_MODEL, "document")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], QUERY_MODEL, "query")[0]


@lru_cache(maxsize=1)
def get_embedding_client() -> BaseEmbeddingClient:
    """Tạo client khi cần; dùng cùng key OpenRouter với LLM."""

    settings = get_settings()
    if settings.use_real_embeddings:
        return VoyageEmbeddingClient(settings.openai_api_key or "")
    return MockEmbeddingClient()

import hashlib
import math
import random
from abc import ABC, abstractmethod
from functools import lru_cache

from core.config import get_settings


class BaseEmbeddingClient(ABC):
    """Đóng gói chức năng truy xuất và xử lý dữ liệu phục vụ hệ thống RAG."""

    dimensions = 1024

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Chuyển danh sách văn bản thành các vectơ nhúng."""

        raise NotImplementedError

    def embed_query(self, text: str) -> list[float]:
        """Chuyển một câu truy vấn thành vectơ nhúng."""

        return self.embed_texts([text])[0]


class MockEmbeddingClient(BaseEmbeddingClient):
    """Đóng gói chức năng truy xuất và xử lý dữ liệu phục vụ hệ thống RAG."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Tạo vectơ giả lập ổn định để kiểm thử mà không gọi mô hình ngoài."""

        vectors = []
        for text in texts:
            seed = int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16) % (2**32)
            rng = random.Random(seed)
            vector = [rng.uniform(-1, 1) for _ in range(self.dimensions)]
            norm = math.sqrt(sum(v * v for v in vector)) or 1
            vectors.append([v / norm for v in vector])
        return vectors


class BgeM3EmbeddingClient(BaseEmbeddingClient):
    """Đóng gói chức năng truy xuất và xử lý dữ liệu phục vụ hệ thống RAG."""

    def __init__(self) -> None:
        """Khởi tạo đối tượng và lưu các phụ thuộc cần thiết."""

        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer("BAAI/bge-m3")

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Tạo vectơ nhúng chuẩn hóa bằng mô hình BGE-M3."""

        values = self.model.encode(texts, normalize_embeddings=True)
        return [list(map(float, row)) for row in values]


@lru_cache(maxsize=1)
def get_embedding_client() -> BaseEmbeddingClient:
    """Dùng một mô hình BGE-M3 cho toàn tiến trình và không giả lập khi cấu hình lỗi."""

    if get_settings().use_real_embeddings:
        return BgeM3EmbeddingClient()
    return MockEmbeddingClient()

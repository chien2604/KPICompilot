"""Tạo chỉ mục tìm kiếm tri thức Gia Viên mà không thay đổi dữ liệu nghiệp vụ."""

import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import db.models  # noqa: E402,F401
from db.database import Base, engine, init_extensions  # noqa: E402
from db.models.rag import KnowledgeChunk  # noqa: E402


def upgrade() -> None:
    """Tạo bảng tri thức và chỉ mục tìm từ khóa tiếng Việt dạng simple."""

    init_extensions()
    with engine.begin() as connection:
        Base.metadata.create_all(bind=connection, tables=[KnowledgeChunk.__table__])
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_text_search "
                "ON knowledge_chunks USING GIN (to_tsvector('simple', content))"
            )
        )
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw "
            "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)"
        ))
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_hnsw "
            "ON document_chunks USING hnsw (embedding vector_cosine_ops)"
        ))


if __name__ == "__main__":
    upgrade()

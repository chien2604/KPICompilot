"""Kiểm tra API nhúng câu hỏi và tìm kiếm Voyage trong knowledge_chunks."""

import argparse

from ai_layer.rag.embedding_client import INDEX_MODEL, get_embedding_client
from core.config import get_settings
from db.database import SessionLocal
from db.models.rag import KnowledgeChunk


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Câu hỏi thử, nên dùng câu ngắn tương tự người dùng")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    if args.top_k < 1 or args.top_k > 20:
        parser.error("--top-k phải từ 1 đến 20")
    if not get_settings().use_real_embeddings:
        raise RuntimeError("Cần USE_REAL_EMBEDDINGS=true để kiểm tra Voyage.")

    vector = get_embedding_client().embed_query(args.query)
    with SessionLocal() as db:
        rows = (
            db.query(KnowledgeChunk)
            .filter(KnowledgeChunk.metadata_json["model"].astext == INDEX_MODEL)
            .order_by(KnowledgeChunk.embedding.cosine_distance(vector))
            .limit(args.top_k)
            .all()
        )
        print(f"Query: voyageai/voyage-4-lite; {len(vector)} chiều. Kết quả: {len(rows)}")
        for row in rows:
            print(f"{row.id}\t{row.source_type}\t{row.title}")


if __name__ == "__main__":
    main()

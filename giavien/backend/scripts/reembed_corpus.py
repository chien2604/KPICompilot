"""Nhúng lại corpus hiện có trong DB, không OCR hay tải lại tài liệu."""

import argparse

from ai_layer.rag.embedding_client import INDEX_MODEL, get_embedding_client
from core.config import get_settings
from db.database import SessionLocal
from db.models.rag import DocumentChunk, KnowledgeChunk

TABLES = {
    "knowledge": KnowledgeChunk,
    "document": DocumentChunk,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Chỉ đếm các chunk cần nhúng lại")
    parser.add_argument("--table", choices=["all", *TABLES], default="all")
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()
    if args.batch_size < 1 or args.batch_size > 100:
        parser.error("--batch-size phải từ 1 đến 100")

    selected = TABLES if args.table == "all" else {args.table: TABLES[args.table]}
    with SessionLocal() as db:
        counts = {}
        for name, model in selected.items():
            counts[name] = db.query(model).filter(
                model.metadata_json["model"].astext.is_distinct_from(INDEX_MODEL)
            ).count()
            print(f"{name}: {counts[name]} chunk cần nhúng lại")
        if args.dry_run or not any(counts.values()):
            return
        if not get_settings().use_real_embeddings:
            raise RuntimeError("Cần USE_REAL_EMBEDDINGS=true để tránh ghi embedding giả.")
        embedder = get_embedding_client()
        for name, model in selected.items():
            updated = 0
            while True:
                rows = db.query(model).filter(
                    model.metadata_json["model"].astext.is_distinct_from(INDEX_MODEL)
                ).order_by(model.id).limit(args.batch_size).all()
                if not rows:
                    break
                vectors = embedder.embed_texts([row.content for row in rows])
                for row, vector in zip(rows, vectors, strict=True):
                    row.embedding = vector
                    row.metadata_json = {**(row.metadata_json or {}), "model": INDEX_MODEL}
                db.commit()
                updated += len(rows)
                print(f"{name}: đã cập nhật {updated}/{counts[name]}", flush=True)


if __name__ == "__main__":
    main()

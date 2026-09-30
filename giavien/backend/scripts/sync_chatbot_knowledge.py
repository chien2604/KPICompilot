"""Lập chỉ mục tri thức và quan hệ Gia Viên sau khi DB đã sẵn sàng."""

from db.database import SessionLocal
from services.chatbot_knowledge_service import ChatbotKnowledgeService


def main() -> None:
    """Đồng bộ nguồn pháp lý, dữ liệu nghiệp vụ và đồ thị theo một lần chạy."""

    with SessionLocal() as database_session:
        result = ChatbotKnowledgeService(database_session).sync_all()
    print(f"Đã lập chỉ mục {result['indexed']} đoạn; cập nhật {result['updated']}, bỏ {result['removed']} đoạn cũ.")


if __name__ == "__main__":
    main()

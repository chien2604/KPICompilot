from datetime import datetime

from db.models.chat import Conversation, ConversationMessage, ConversationSummary
from sqlalchemy.orm import Session


class ConversationRepository:
    """Đóng gói thao tác lưu và truy vấn dữ liệu tương ứng."""

    def __init__(self, db: Session) -> None:
        """Khởi tạo đối tượng và lưu các phụ thuộc cần thiết."""

        self.db = db

    def create(
        self, user_id: int | None, title: str = "Cuộc hội thoại mới"
    ) -> Conversation:
        """Tạo bản ghi mới từ dữ liệu đầu vào đã kiểm tra."""

        conversation = Conversation(user_id=user_id, title=title)
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def list_active(self, user_id: int | None = None) -> list[Conversation]:
        """Liệt kê các bản ghi phù hợp với phạm vi cho phép."""

        query = self.db.query(Conversation).filter(Conversation.is_deleted.is_(False))
        if user_id is not None:
            query = query.filter(Conversation.user_id == user_id)
        return query.order_by(Conversation.updated_at.desc()).all()

    def get_active(
        self, conversation_id: int, user_id: int | None = None
    ) -> Conversation | None:
        """Lấy hội thoại chưa xóa theo mã và chủ sở hữu tùy chọn."""

        query = self.db.query(Conversation).filter(
            Conversation.conversation_id == conversation_id,
            Conversation.is_deleted.is_(False),
        )
        if user_id is not None:
            query = query.filter(Conversation.user_id == user_id)
        return query.first()

    def update_title(self, conversation: Conversation, title: str) -> Conversation:
        """Cập nhật dữ liệu được chỉ định sau khi kiểm tra đầu vào."""

        conversation.title = title.strip()[:255] or "Cuộc hội thoại mới"
        conversation.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def soft_delete(self, conversation: Conversation) -> None:
        """Đánh dấu xóa hội thoại mà vẫn giữ lại dữ liệu lịch sử."""

        conversation.is_deleted = True
        conversation.updated_at = datetime.utcnow()
        self.db.commit()

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        intent: str | None = None,
        metadata_json: dict | None = None,
    ) -> ConversationMessage:
        """Thêm tin nhắn vào hội thoại và cập nhật thời điểm hoạt động."""

        message = ConversationMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            intent=intent,
            metadata_json=metadata_json or {},
        )
        conversation = self.db.get(Conversation, conversation_id)
        if conversation:
            conversation.updated_at = datetime.utcnow()
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message

    def list_messages(
        self, conversation_id: int, limit: int | None = None
    ) -> list[ConversationMessage]:
        """Liệt kê các bản ghi phù hợp với phạm vi cho phép."""

        query = (
            self.db.query(ConversationMessage)
            .filter(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at.asc())
        )
        if limit:
            rows = (
                query.order_by(None)
                .order_by(ConversationMessage.created_at.desc())
                .limit(limit)
                .all()
            )
            return list(reversed(rows))
        return query.all()

    def count_messages(self, conversation_id: int) -> int:
        """Đếm tổng số tin nhắn hiện có trong một hội thoại."""

        return (
            self.db.query(ConversationMessage)
            .filter(ConversationMessage.conversation_id == conversation_id)
            .count()
        )

    def get_summary(self, conversation_id: int) -> ConversationSummary | None:
        """Lấy bản tóm tắt đã lưu của một hội thoại."""

        return self.db.get(ConversationSummary, conversation_id)

    def upsert_summary(self, conversation_id: int, summary: str) -> ConversationSummary:
        """Tạo mới hoặc cập nhật bản tóm tắt của một hội thoại."""

        row = self.db.get(ConversationSummary, conversation_id)
        if not row:
            row = ConversationSummary(conversation_id=conversation_id, summary=summary)
            self.db.add(row)
        else:
            row.summary = summary
            row.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(row)
        return row

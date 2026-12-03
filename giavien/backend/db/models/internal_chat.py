"""Persistent, department-scoped conversations between exactly two people."""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.database import Base


class InternalConversation(Base):
    __tablename__ = "chat_conversations"
    __table_args__ = (
        CheckConstraint("user_low_id < user_high_id", name="ck_chat_ordered_pair"),
        UniqueConstraint("department_id", "user_low_id", "user_high_id", name="uq_chat_department_pair"),
        Index("ix_chat_department_updated", "department_id", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    # Ordered foreign keys enforce exactly two distinct participants, without a join table.
    user_low_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    user_high_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InternalMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("sender_id", "client_message_id", name="uq_chat_sender_client_message"),
        CheckConstraint("char_length(btrim(body)) BETWEEN 1 AND 2000", name="ck_chat_message_body"),
        Index("ix_chat_messages_conversation_id", "conversation_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("chat_conversations.id"), nullable=False)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    client_message_id: Mapped[str] = mapped_column(String(36), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attachments: Mapped[list["InternalAttachment"]] = relationship(lazy="selectin", order_by="InternalAttachment.id")


class InternalAttachment(Base):
    __tablename__ = "chat_attachments"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_chat_attachment_size"),
        Index("ix_chat_attachment_message", "message_id", "id"),
        Index("ix_chat_attachment_cleanup", "storage_purged", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("chat_messages.id"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    extension: Mapped[str] = mapped_column(String(10), nullable=False)
    media_type: Mapped[str] = mapped_column(String(150), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    storage_purged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class InternalReadState(Base):
    __tablename__ = "chat_user_states"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("chat_conversations.id"), primary_key=True)
    last_read_message_id: Mapped[int] = mapped_column(ForeignKey("chat_messages.id"), nullable=False)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

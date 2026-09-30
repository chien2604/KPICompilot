from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ConversationCreateIn(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    user_id: int | None = None


class ConversationOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    conversation_id: int
    user_id: int | None = None
    title: str
    created_at: datetime
    updated_at: datetime
    is_deleted: bool = False

    model_config = ConfigDict(from_attributes=True)


class ConversationMessageOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    message_id: int
    conversation_id: int
    role: str
    content: str
    intent: str | None = None
    metadata_json: dict = {}
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationDetailOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    conversation: ConversationOut
    messages: list[ConversationMessageOut]
    summary: str = ""

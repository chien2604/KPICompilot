from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DirectChatIn(BaseModel):
    target_user_id: int = Field(gt=0)


class ReadChatIn(BaseModel):
    last_read_message_id: int = Field(gt=0)


class ChatEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["subscribe", "unsubscribe", "message.send", "typing.start", "typing.stop", "heartbeat"]
    conversation_id: int | None = Field(default=None, gt=0)
    client_message_id: UUID | None = None
    body: str | None = Field(default=None, max_length=2000)
    request_id: str | None = Field(default=None, max_length=100)

    @field_validator("body")
    @classmethod
    def nonblank_body(cls, value):
        if value is not None and (not value.strip() or "\x00" in value):
            raise ValueError("Tin nhắn không được rỗng hoặc chứa ký tự null.")
        return value.strip() if value is not None else None


class ChatAuth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["auth"]
    token: str = Field(min_length=1, max_length=8192)

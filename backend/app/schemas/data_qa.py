"""问数接口契约。身份由中间件提供，客户端只能提交问题或新标题。"""
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

from app.schemas.common import ORMModel


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: int | None = Field(default=None, gt=0, le=2147483647, strict=True)
    content: str

    @field_validator("content")
    @classmethod
    def validate_content(cls, content: str) -> str:
        content = content.strip()
        if not content or "\x00" in content:
            raise PydanticCustomError("invalid_content", "请输入你的问题")
        if len(content) > 1000:
            raise PydanticCustomError("content_too_long", "内容不能超过 1000 字")
        return content


class RenameConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str

    @field_validator("title")
    @classmethod
    def validate_title(cls, title: str) -> str:
        title = title.strip()
        if not 1 <= len(title) <= 50 or "\x00" in title:
            raise PydanticCustomError("invalid_title", "请输入会话名称，最多 50 字")
        return title


class Conversation(ORMModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class Message(ORMModel):
    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    status: Literal["pending", "completed", "failed"]
    content: str | None
    reply_to_id: int | None
    agent_name: str | None
    created_at: datetime
    updated_at: datetime


class ConversationList(BaseModel):
    items: list[Conversation]


class ConversationDetail(BaseModel):
    conversation: Conversation
    messages: list[Message]


class MessageDetail(BaseModel):
    conversation: Conversation
    message: Message


class Turn(BaseModel):
    conversation: Conversation
    question: Message
    reply: Message


class DeletedConversation(BaseModel):
    id: int


T = TypeVar("T")


class Result(BaseModel, Generic[T]):
    code: Literal[0]
    message: str
    data: T

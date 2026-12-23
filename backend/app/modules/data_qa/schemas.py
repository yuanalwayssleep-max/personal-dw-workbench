"""问数接口契约。身份由中间件提供，只接收提问和用户自己上传的附件标识。"""
from datetime import datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.modules.agent_tasks.schemas import parse_command
from app.shared.schemas import ORMModel
from app.modules.data_qa.file_content import MAX_ATTACHMENTS


class Attachment(BaseModel):
    attachmentId: str
    fileName: str
    fileSize: int
    fileType: Literal["file", "image"]
    previewUrl: str | None = None
    extractStatus: Literal["success", "empty", "failed"]


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = ""
    attachmentIds: list[str] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)

    @field_validator("attachmentIds", mode="before")
    @classmethod
    def validate_count(cls, value):
        if isinstance(value, list) and len(value) > MAX_ATTACHMENTS:
            raise PydanticCustomError("attachment_limit", "单次提问最多上传 3 个附件")
        return value

    @model_validator(mode="after")
    def validate_question(self):
        if len(set(self.attachmentIds)) != len(self.attachmentIds):
            raise PydanticCustomError("duplicate_attachment", "附件不能重复")
        try:
            if any(str(UUID(key)) != key for key in self.attachmentIds):
                raise ValueError
        except ValueError:
            raise PydanticCustomError("invalid_attachment", "附件标识无效") from None
        if self.attachmentIds:
            if self.content.startswith("/code_agent"):
                raise PydanticCustomError("command_attachment", "代码任务指令不支持附件")
            self.content = self.content or "请阅读附件内容"
        elif not self.content:
            raise PydanticCustomError("invalid_content", "请输入你的问题")
        return self

    @field_validator("content")
    @classmethod
    def validate_content(cls, content: str) -> str:
        content = content.strip()
        if "\x00" in content:
            raise PydanticCustomError("invalid_content", "请输入你的问题")
        if len(content) > 1000:
            raise PydanticCustomError("content_too_long", "内容不能超过 1000 字")
        if content.startswith("/code_agent"):
            try:
                parse_command(content)
            except ValueError:
                raise PydanticCustomError(
                    "invalid_code_agent", "请使用 /code_agent 加任务 JSON（不含 llm 或凭据），或 get、cancel 加任务 ID"
                ) from None
        return content


class Conversation(ORMModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class Message(ORMModel):
    attachments: list[Attachment] = Field(default_factory=list)
    attachmentIds: list[str] = Field(default_factory=list)
    attachmentTip: str = ""
    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    status: Literal["pending", "completed", "failed"]
    content: str | None
    reply_to_id: int | None
    agent_name: str | None
    created_at: datetime
    updated_at: datetime


class ConversationDetail(BaseModel):
    conversation: Conversation | None = None
    messages: list[Message]
    has_more: bool = False
    pending_id: int | None = None


class MessageDetail(BaseModel):
    attachmentTip: str = ""
    conversation: Conversation
    message: Message


class Turn(BaseModel):
    attachmentTip: str = ""
    conversation: Conversation
    question: Message
    reply: Message


class ClearResult(BaseModel):
    cleared: bool


T = TypeVar("T")


class Result(BaseModel, Generic[T]):
    code: Literal[0]
    message: str
    data: T

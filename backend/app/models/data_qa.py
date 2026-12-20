"""问数消息随会话删除，用户归属由会话统一管理。"""
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String,
    Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class QaConversation(Base):
    __tablename__ = "qa_conversation"
    __table_args__ = (
        CheckConstraint("btrim(user_id) <> '' AND btrim(title) <> ''", name="ck_qa_owner_title"),
        Index("ix_qa_recent", "user_id", text("updated_at DESC"), text("id DESC")),
        {"comment": "智能问数会话"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="会话主键")
    user_id: Mapped[str] = mapped_column(String(128), comment="登录中间件验证的用户标识")
    title: Mapped[str] = mapped_column(String(50), comment="首问自动命名或用户修改的会话名称")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="首问创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="会话最近变动时间")


class QaMessage(Base):
    __tablename__ = "qa_message"
    __table_args__ = (
        UniqueConstraint("conversation_id", "id", name="uq_qa_message_scope"),
        ForeignKeyConstraint(
            ["conversation_id", "reply_to_id"], ["qa_message.conversation_id", "qa_message.id"],
            name="fk_qa_question", ondelete="CASCADE",
        ),
        UniqueConstraint("reply_to_id", name="uq_qa_reply"),
        CheckConstraint(
            "(role = 'user' AND status = 'completed' AND reply_to_id IS NULL "
            "AND agent_name IS NULL AND char_length(content) <= 1000) OR "
            "(role = 'assistant' AND reply_to_id IS NOT NULL AND reply_to_id < id)", name="ck_qa_role",
        ),
        CheckConstraint(
            "(status = 'completed' AND content IS NOT NULL AND btrim(content) <> '') OR "
            "(status IN ('pending', 'failed') AND content IS NULL AND agent_name IS NULL)", name="ck_qa_content",
        ),
        Index("ix_qa_history", "conversation_id", "created_at", "id"),
        Index("uq_qa_pending", "conversation_id", unique=True, postgresql_where=text("status = 'pending'")),
        {"comment": "智能问数消息，每次问答两行，重试更新原回复"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="消息主键")
    conversation_id: Mapped[int] = mapped_column(ForeignKey("qa_conversation.id", ondelete="CASCADE"), comment="所属会话")
    role: Mapped[str] = mapped_column(String(16), comment="user 提问，assistant 回复")
    status: Mapped[str] = mapped_column(String(16), comment="pending 生成中，completed 已完成，failed 可重试")
    content: Mapped[str | None] = mapped_column(Text, comment="纯文本正文，生成中或失败时为空")
    reply_to_id: Mapped[int | None] = mapped_column(comment="回复所对应的同会话问题 ID")
    agent_name: Mapped[str | None] = mapped_column(String(64), comment="生成回复的 LangGraph 节点名称")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="插入时间，重试不变")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="最近状态变化时间，区分同一回复的不同尝试")

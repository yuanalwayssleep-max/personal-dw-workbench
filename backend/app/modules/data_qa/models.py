"""问数消息随会话删除，用户归属由会话统一管理。"""
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String,
    BigInteger, PrimaryKeyConstraint, SmallInteger, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class QaConversation(Base):
    __tablename__ = "t_qa_conversation"
    __table_args__ = (
        CheckConstraint("btrim(user_id) <> '' AND btrim(title) <> ''", name="ck_qa_owner_title"),
        UniqueConstraint("user_id", name="uq_qa_conversation_user"),
        Index("ix_qa_recent", "user_id", text("updated_at DESC"), text("id DESC")),
        {"comment": "智能问数会话"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, comment="会话主键")
    user_id: Mapped[str] = mapped_column(String(128), comment="登录中间件验证的用户标识")
    title: Mapped[str] = mapped_column(String(50), comment="首问自动命名或用户修改的会话名称")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="首问创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="会话最近变动时间")


class QaMessage(Base):
    __tablename__ = "t_qa_message"
    __table_args__ = (
        UniqueConstraint("conversation_id", "id", name="uq_qa_message_scope"),
        ForeignKeyConstraint(
            ["conversation_id", "reply_to_id"], ["t_qa_message.conversation_id", "t_qa_message.id"],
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
    conversation_id: Mapped[int] = mapped_column(ForeignKey("t_qa_conversation.id", ondelete="CASCADE"), comment="所属会话")
    role: Mapped[str] = mapped_column(String(16), comment="user 提问，assistant 回复")
    status: Mapped[str] = mapped_column(String(16), comment="pending 生成中，completed 已完成，failed 可重试")
    content: Mapped[str | None] = mapped_column(Text, comment="纯文本正文，生成中或失败时为空")
    reply_to_id: Mapped[int | None] = mapped_column(comment="回复所对应的同会话问题 ID")
    agent_name: Mapped[str | None] = mapped_column(String(64), comment="生成回复的 LangGraph 节点名称")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="插入时间，重试不变")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="最近状态变化时间，区分同一回复的不同尝试")


class QaAttachment(Base):
    """未发送时不绑定消息。发送后只属于原提问，可随原回复重试。"""
    __tablename__ = "t_qa_attachment"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_qa_attachment"),
        UniqueConstraint("message_id", "position", name="uk_qa_attachment_message_position"),
        CheckConstraint("(message_id IS NULL AND position IS NULL) OR "
                        "(message_id IS NOT NULL AND position IS NOT NULL AND position BETWEEN 1 AND 3)",
                        name="ck_qa_attachment_position"),
        CheckConstraint("file_type IN ('image','file')", name="ck_qa_attachment_file_type"),
        CheckConstraint("file_size BETWEEN 0 AND 10485760", name="ck_qa_attachment_file_size"),
        CheckConstraint("extract_status IN ('success','empty','failed')", name="ck_qa_attachment_extract_status"),
        Index("idx_qa_attachment_user_created", "user_id", "created_at"),
        {"comment": "智能问答单次提问附件，上传后由本人绑定一次"},
    )

    id: Mapped[str] = mapped_column(String(36), comment="服务端生成的附件 UUID")
    user_id: Mapped[str] = mapped_column(String(128), comment="上传用户标识")
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("t_qa_message.id", ondelete="CASCADE", name="fk_qa_attachment_message_id"), comment="用户提问编号，未发送时为空")
    position: Mapped[int | None] = mapped_column(SmallInteger, comment="附件在本轮的顺序，从 1 开始")
    file_name: Mapped[str] = mapped_column(String(255), comment="仅用于展示的原文件名")
    file_type: Mapped[str] = mapped_column(String(16), comment="image 图片或 file 文档")
    mime_type: Mapped[str] = mapped_column(String(128), comment="经校验的存储文件媒体类型")
    file_size: Mapped[int] = mapped_column(BigInteger, comment="原始文件字节数")
    storage_path: Mapped[str] = mapped_column(String(64), comment="私有附件目录中的随机文件名")
    extract_status: Mapped[str] = mapped_column(String(16), comment="抽取结果 success、empty 或 failed")
    extract_text: Mapped[str | None] = mapped_column(Text, deferred=True, comment="最多 8000 字的提问补充文本，图片为空")
    vision_skipped: Mapped[bool] = mapped_column(server_default=text("false"), comment="图片未参与本轮视觉推理")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="上传时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="修改时间")
    created_by: Mapped[str] = mapped_column(Text, server_default=text("coalesce(nullif(current_setting('app.actor_id', true), ''), 'system')"), comment="创建人")
    updated_by: Mapped[str] = mapped_column(Text, server_default=text("coalesce(nullif(current_setting('app.actor_id', true), ''), 'system')"), comment="修改人")

"""每个实际模型请求至多一条正文，查询统计不加载大字段。"""
from datetime import datetime

from sqlalchemy import (BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary,
                        PrimaryKeyConstraint, SmallInteger, String, Text, func, text)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ModelLog(Base):
    __tablename__ = 't_agent_model_log'
    __table_args__ = (
        PrimaryKeyConstraint('request_id', name='pk_agent_model_log'),
        CheckConstraint('input_size >= 0 AND output_size >= 0 AND compressed_size >= 0',
                        name='ck_agent_model_log_sizes'),
        Index('idx_agent_model_log_created', 'created_at'),
        Index('idx_agent_model_log_conversation', 'conversation_id',
              postgresql_where=text('conversation_id IS NOT NULL')),
        {'comment': '模型调用脱敏正文，独立于调用统计过期，随来源问答会话删除'},
    )
    request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey('t_agent_model_call.request_id', ondelete='CASCADE',
                               name='fk_agent_model_log_request'), comment='实际模型调用唯一编号')
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey('t_qa_conversation.id', ondelete='CASCADE', name='fk_agent_model_log_conversation'),
        comment='来源问答会话，阻止已清除会话的延迟写入')
    provider_request_id: Mapped[str | None] = mapped_column(Text, comment='供应商响应编号')
    input_content: Mapped[bytes | None] = mapped_column(LargeBinary, comment='脱敏压缩的输入 JSON')
    output_content: Mapped[bytes | None] = mapped_column(LargeBinary, comment='脱敏压缩的输出 JSON')
    compression: Mapped[str] = mapped_column(String(16), server_default='zstd', comment='压缩算法')
    format_version: Mapped[int] = mapped_column(SmallInteger, server_default='1', comment='正文格式版本')
    input_size: Mapped[int] = mapped_column(BigInteger, comment='原始输入字节数')
    output_size: Mapped[int] = mapped_column(BigInteger, comment='已接收原始输出字节数')
    compressed_size: Mapped[int] = mapped_column(BigInteger, comment='正文压缩后字节总数')
    input_truncated: Mapped[bool] = mapped_column(comment='输入是否不完整')
    output_truncated: Mapped[bool] = mapped_column(comment='输出是否不完整')
    http_status: Mapped[int | None] = mapped_column(SmallInteger, comment='上游 HTTP 状态码')
    is_stream: Mapped[bool] = mapped_column(comment='是否为流式请求')
    error_message: Mapped[str | None] = mapped_column(Text, comment='不含原文的异常摘要')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='创建时间')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='修改时间')
    created_by: Mapped[str] = mapped_column(Text, server_default='system', comment='创建人')
    updated_by: Mapped[str] = mapped_column(Text, server_default='system', comment='修改人')

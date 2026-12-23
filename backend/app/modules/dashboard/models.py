"""运行记录仅保留统计元数据，来源和问答编号为历史引用，不随源记录级联删除。"""
from datetime import datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, PrimaryKeyConstraint,
    String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class _Execution:
    id: Mapped[int] = mapped_column(BigInteger, Identity(), comment="记录主键")
    run_id: Mapped[str] = mapped_column(String(36), comment="智能体执行唯一编号")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), comment="实际开始时间")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment="实际结束时间，执行中为空")
    status: Mapped[str] = mapped_column(String(16), comment="running 执行中、succeeded 成功、failed 失败、cancelled 取消")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment="修改时间")
    created_by: Mapped[str] = mapped_column(
        Text, server_default=text("coalesce(nullif(current_setting('app.actor_id', true), ''), 'system')"), comment="创建人")
    updated_by: Mapped[str] = mapped_column(
        Text, server_default=text("coalesce(nullif(current_setting('app.actor_id', true), ''), 'system')"), comment="修改人")


class AgentRun(_Execution, Base):
    __tablename__ = "t_agent_run"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_agent_run"),
        UniqueConstraint("run_id", name="uk_agent_run_run_id"),
        CheckConstraint("status IN ('running','succeeded','failed','cancelled')", name="ck_agent_run_status"),
        Index("idx_agent_run_user_started", "user_id", "started_at"),
        Index("idx_agent_run_user_turn", "user_id", "turn_id", postgresql_where=text("turn_id IS NOT NULL")),
        {"comment": "智能体每次实际开始执行的记录，含失败与重试"},
    )

    parent_run_id: Mapped[str | None] = mapped_column(String(36), comment="上级执行编号，顶层或独立执行为空")
    user_id: Mapped[str] = mapped_column(String(128), comment="用户操作发起人标识")
    project_id: Mapped[str | None] = mapped_column(Text, comment="执行时所属项目编号，未绑定时为空")
    source_type: Mapped[str] = mapped_column(String(32), comment="来源 data_qa 问答、agent_task 独立任务、requirement 需求、workbench 工作台")
    source_id: Mapped[str] = mapped_column(Text, comment="来源业务记录编号")
    conversation_id: Mapped[int | None] = mapped_column(BigInteger, comment="问答会话编号，非对话任务为空")
    turn_id: Mapped[int | None] = mapped_column(BigInteger, comment="问答用户消息编号，非对话任务为空")
    agent_code: Mapped[str] = mapped_column(String(64), comment="统一智能体编码")


class AgentModelCall(_Execution, Base):
    __tablename__ = "t_agent_model_call"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_agent_model_call"),
        UniqueConstraint("request_id", name="uk_agent_model_call_request_id"),
        CheckConstraint("status IN ('running','succeeded','failed','cancelled')", name="ck_agent_model_call_status"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="ck_agent_model_call_tokens"),
        Index("idx_agent_model_call_run_started", "run_id", "started_at"),
        Index("idx_agent_model_call_started_at", "started_at"),
        {"comment": "每次实际发出的模型请求及其最终用量，重试单独记录"},
    )

    request_id: Mapped[str] = mapped_column(String(36), comment="本次实际请求唯一编号")
    run_id: Mapped[str] = mapped_column(
        ForeignKey("t_agent_run.run_id", name="fk_agent_model_call_run_id", ondelete="RESTRICT"),
        comment="所属智能体执行编号")
    call_stage: Mapped[str | None] = mapped_column(String(64), comment="实际请求发生时的调用阶段，历史未记录时为空")
    business_node: Mapped[str | None] = mapped_column(String(64), comment="正在生成或复核的业务节点编码，无对应节点时为空")
    model_name: Mapped[str] = mapped_column(Text, comment="请求模型名称")
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, comment="请求耗时，毫秒，未完成时为空")
    input_tokens: Mapped[int | None] = mapped_column(BigInteger, comment="输入 Token 数，用量未知时为空")
    output_tokens: Mapped[int | None] = mapped_column(BigInteger, comment="输出 Token 数，用量未知时为空")

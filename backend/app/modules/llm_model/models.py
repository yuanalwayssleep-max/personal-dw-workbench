from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, FetchedValue, Identity, PrimaryKeyConstraint, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ModelConfig(Base):
    __tablename__ = 't_llm_model_config'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='pk_llm_model_config'),
        UniqueConstraint('base_url', 'model_name', name='uk_llm_model_config_base_url_model_name'),
        CheckConstraint("status IN ('untested','available','unavailable')", name='ck_llm_model_config_status'),
        {'comment': 'Agent 模型配置明细，每行对应一个服务地址下的一个模型'},
    )

    id: Mapped[int] = mapped_column(Identity(), comment='模型配置编号')
    model_name: Mapped[str] = mapped_column(String(128), comment='服务商 API 接受的模型 ID')
    base_url: Mapped[str] = mapped_column(String(512), comment='模型服务根地址，含可选版本路径')
    api_key_ciphertext: Mapped[str] = mapped_column(Text, deferred=True, comment='敏感凭据，仅存储密文')
    provider: Mapped[str] = mapped_column(String(128), comment='模型厂商')
    status: Mapped[str] = mapped_column(String(32), server_default='untested',
                                        comment='untested 未测试、available 正常、unavailable 异常')
    remark: Mapped[str | None] = mapped_column(String(500), comment='可选备注')
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment='最近测试完成时间，空表示未测试')
    last_test_error: Mapped[str | None] = mapped_column(Text, comment='最近测试的脱敏错误，正常或未测试时为空')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), comment='创建时间')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 server_onupdate=FetchedValue(), comment='最近更新时间，含测试结果更新')
    created_by: Mapped[str] = mapped_column(Text, server_default=FetchedValue(), comment='创建人标识')
    updated_by: Mapped[str] = mapped_column(Text, server_default=FetchedValue(), server_onupdate=FetchedValue(),
                                            comment='最近更新人标识')

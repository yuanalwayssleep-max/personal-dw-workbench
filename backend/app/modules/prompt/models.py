"""系统设置中的提示词，分类名称保存写入时的节点名称。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Prompt(Base):
    __tablename__ = 't_agent_prompt'
    __table_args__ = (
        Index('ix_agent_prompt_create_time', 'create_time'),
        CheckConstraint("btrim(content) <> ''", name='ck_prompt_content_not_blank'),
        {'comment': '系统设置提示词'},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='提示词编号')
    cat_l1_id: Mapped[str] = mapped_column(String(64), comment='工作台一级节点编码')
    cat_l1_name: Mapped[str] = mapped_column(String(128), comment='一级分类名称快照')
    cat_l2_id: Mapped[str] = mapped_column(String(64), comment='工作台二级节点编码')
    cat_l2_name: Mapped[str] = mapped_column(String(128), comment='二级分类名称快照')
    content: Mapped[str] = mapped_column(String(5000), comment='提示词正文')
    create_by: Mapped[str] = mapped_column(String(64), comment='创建用户 ID')
    create_time: Mapped[datetime] = mapped_column(DateTime, comment='创建时间，UTC')
    update_time: Mapped[datetime] = mapped_column(DateTime, comment='修改时间，UTC')

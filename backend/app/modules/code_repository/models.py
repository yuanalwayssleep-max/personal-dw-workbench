"""代码仓库登记与知识条目来源映射。"""
from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class CodeRepo(Base):
    __tablename__ = 't_git_repo'
    __table_args__ = (
        UniqueConstraint('repo_url', name='uq_code_repo_url'),
        CheckConstraint("sync_status IN ('WAITING','SYNCING','SUCCESS','FAILED')", name='ck_code_repo_sync_status'),
        {'comment': '代码仓库知识库登记信息'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='仓库主键')
    repo_url: Mapped[str] = mapped_column(String(512), nullable=False, comment='规范化的HTTP或HTTPS仓库地址，全局唯一')
    project_desc: Mapped[str] = mapped_column(String(1024), nullable=False, comment='项目描述')
    default_branch: Mapped[str] = mapped_column(String(128), default='main', server_default='main', nullable=False, comment='同步分支，默认main')
    access_token: Mapped[str | None] = mapped_column(Text, comment='仓库GitHub访问凭据的Fernet密文，不通过接口回显')
    sync_status: Mapped[str] = mapped_column(String(16), default='WAITING', server_default='WAITING', nullable=False, comment='同步状态：WAITING待同步、SYNCING同步中、SUCCESS成功、FAILED失败')
    fail_reason: Mapped[str | None] = mapped_column(String(512), comment='失败原因，不保存仓库凭据或原始命令输出')
    last_sync_time: Mapped[datetime | None] = mapped_column(DateTime, comment='最近同步成功时间，UTC')
    created_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment='登记时间，UTC')
    updated_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, comment='最近修改时间，UTC')

    @property
    def has_access_token(self) -> bool:
        return bool(self.access_token)


class CodeRepoNote(Base):
    __tablename__ = 't_git_repo_note_rel'
    __table_args__ = (
        UniqueConstraint('repo_id', 'file_path', name='uq_code_repo_note_path'),
        Index('ix_code_repo_note_repo', 'repo_id'),
        {'comment': '仓库与知识笔记来源映射，用于重同步替换及删除清理'},
    )
    note_id: Mapped[int] = mapped_column(ForeignKey('t_kb_note.id', ondelete='CASCADE'), primary_key=True, comment='知识笔记主键')
    repo_id: Mapped[int] = mapped_column(ForeignKey('t_git_repo.id', ondelete='CASCADE'), nullable=False, comment='来源仓库主键')
    file_path: Mapped[str] = mapped_column(String(2048), nullable=False, comment='源码相对路径，空串表示仓库元数据条目')

"""同一个镜像可以有多个服务器和标签，层信息按完整镜像 ID 共享。"""
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DockerImage(Base):
    __tablename__ = 't_env_image'
    __table_args__ = (
        UniqueConstraint('server_id', 'repository', 'tag', name='uk_docker_image_ref'),
        Index('idx_docker_image_id', 'image_id'),
        {'comment': '服务器当前镜像清单'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='镜像清单记录编号')
    server_id: Mapped[int] = mapped_column(ForeignKey('t_env_server.id', ondelete='CASCADE'), comment='服务器编号')
    repository: Mapped[str] = mapped_column(String(512), comment='镜像仓库路径')
    tag: Mapped[str] = mapped_column(String(128), comment='镜像标签')
    image_id: Mapped[str] = mapped_column(String(128), comment='Docker 完整镜像 ID')
    size: Mapped[int | None] = mapped_column(BigInteger, comment='镜像大小，字节')
    create_time: Mapped[datetime | None] = mapped_column(comment='镜像创建时间，UTC')
    update_time: Mapped[datetime] = mapped_column(comment='采集时间，UTC')


class DockerImageLayerDetail(Base):
    __tablename__ = 't_env_image_layer'
    __table_args__ = (
        UniqueConstraint('image_id', 'layer_order', name='uk_image_layer'),
        Index('idx_image_id', 'image_id'),
        CheckConstraint('layer_order >= 1', name='ck_image_layer_order'),
        {'comment': 'Docker 镜像层明细'},
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='层明细编号')
    image_id: Mapped[str] = mapped_column(String(128), comment='Docker 完整镜像 ID')
    layer_order: Mapped[int] = mapped_column(comment='从基础层开始的序号，从 1 起')
    layer_digest: Mapped[str] = mapped_column(String(128), comment='RootFS 层摘要')
    layer_size: Mapped[int | None] = mapped_column(BigInteger, comment='层大小，字节')
    create_time: Mapped[datetime | None] = mapped_column(comment='层创建时间，UTC')
    update_time: Mapped[datetime] = mapped_column(comment='采集时间，UTC')

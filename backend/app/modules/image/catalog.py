"""读取镜像清单和按层序号分页的明细。"""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.modules.image.models import DockerImage as Image, DockerImageLayerDetail as Layer
from app.modules.server.models import ExecutionServer
from app.modules.server.service import timestamp


def list_images(db: Session, server_id: int | None, keyword: str, page: int, size: int,
                name: str | None = None, tag: str | None = None):
    query = select(Image, ExecutionServer.name).join(ExecutionServer, ExecutionServer.id == Image.server_id)
    if server_id is not None:
        query = query.where(Image.server_id == server_id)
    if name:
        # 预设按仓库末段匹配，共用同一仓库的工具还需要区分标签。
        query = query.where(or_(Image.repository == name, Image.repository.endswith('/' + name, autoescape=True)))
    if tag:
        query = query.where(Image.tag == tag)
    if keyword:
        query = query.where(or_(*(col.icontains(keyword, autoescape=True)
                                  for col in (Image.repository, Image.tag, Image.image_id))))
    try:
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        rows = db.execute(query.order_by(Image.update_time.desc(), Image.id.desc())
                          .offset((page - 1) * size).limit(size))
        return dict(total=total, pageNo=page, pageSize=size, list=[
            dict(id=row.id, imageId=row.image_id, imageName=row.repository.rsplit('/', 1)[-1], tag=row.tag,
                 serverId=row.server_id, serverName=server_name, size=row.size, repository=row.repository,
                 createTime=timestamp(row.create_time) if row.create_time else None)
            for row, server_name in rows
        ])
    except SQLAlchemyError:
        raise HTTPException(500, '加载镜像列表失败，请稍后重试') from None


def layers(db: Session, image_id: str, page: int, size: int):
    try:
        # 同一摘要可被多台服务器或多个标签共享，不能用残留层判断镜像是否存在。
        if db.scalar(select(Image.id).where(Image.image_id == image_id).limit(1)) is None:
            return None
        condition = Layer.image_id == image_id
        total = db.scalar(select(func.count()).select_from(Layer).where(condition))
        rows = db.scalars(select(Layer).where(condition).order_by(Layer.layer_order)
                          .offset((page - 1) * size).limit(size))
        return dict(total=total, pageNo=page, pageSize=size, list=[
            dict(layerOrder=row.layer_order, layerDigest=row.layer_digest, layerSize=row.layer_size,
                 createTime=timestamp(row.create_time) if row.create_time else None)
            for row in rows
        ])
    except SQLAlchemyError:
        raise HTTPException(500, '加载镜像层明细失败，请稍后重试') from None

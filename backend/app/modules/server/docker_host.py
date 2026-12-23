"""将服务器记录转为脱离数据库会话的连接参数。凭据在建连时解密。"""
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.infrastructure.docker import client as docker
from app.modules.server.models import ExecutionServer
from app.modules.server.repository import ServerRepository


def server_snapshot(row: ExecutionServer) -> docker.Server:
    return docker.Server(id=row.id, name=row.name, host=row.host, port=row.port,
                         account=row.account, credential=row.credential)


def load_server(db: Session, server_id: int) -> docker.Server:
    """读取已启用服务器后关闭本次查询会话，已有事务的调用方直接使用 server_snapshot。"""
    try:
        row = ServerRepository().get(db, server_id)
        if row is None:
            raise docker.DockerError('服务器不存在')
        if row.status != 1:
            raise docker.DockerError('服务器已停用')
        return server_snapshot(row)
    except SQLAlchemyError:
        raise docker.DockerError('读取服务器配置失败，请稍后重试') from None
    finally:
        # 在 SSH 连接和镜像下载之前归还工作台数据库连接。
        db.close()

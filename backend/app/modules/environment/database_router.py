"""环境管理下的数据库连接与即时探活。"""
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.core.response import ok
from app.modules.environment.database_schemas import ConnectionTest, ConnectionWrite
from app.modules.environment import database_service as service
from app.infrastructure.database.probe import probe

router = APIRouter(prefix='/env/{envId}/db-connections', tags=['数据库管理'])
EnvId = Annotated[int, Path(alias='envId', ge=1, le=2147483647)]
RecordId = Annotated[int, Path(alias='id', ge=1, le=9223372036854775807)]
Database = Annotated[Session, Depends(get_db)]
UserId = Annotated[str, Depends(get_current_user_id)]


@router.get('')
def list_connections(env_id: EnvId, db: Database):
    return ok(service.list_connections(db, env_id))


@router.post('', status_code=201)
def create_connection(env_id: EnvId, body: ConnectionWrite, user_id: UserId, db: Database):
    return ok(service.save(db, env_id, body, user_id), '保存成功')


@router.post('/test')
def test_connection(env_id: EnvId, body: ConnectionTest, db: Database):
    started = monotonic()
    password = service.test_password(db, env_id, body)
    db.rollback()  # 外连期间释放工作台数据库的只读事务和连接。
    return ok(probe(body, password, started=started))


@router.put('/{id}')
def update_connection(env_id: EnvId, record_id: RecordId, body: ConnectionWrite, user_id: UserId, db: Database):
    return ok(service.save(db, env_id, body, user_id, record_id), '保存成功')


@router.delete('/{id}')
def delete_connection(env_id: EnvId, record_id: RecordId, db: Database):
    service.remove(db, env_id, record_id)
    return ok(None, '删除成功')

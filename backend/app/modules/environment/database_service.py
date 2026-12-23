"""按所属环境读写数据库连接，凭据只用于测试连接。"""
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.modules.environment.database_models import EnvDbConnection as Connection
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.environment.credentials import password_for_connection, password_for_storage
from app.modules.environment.database_schemas import ConnectionTest, ConnectionWrite


# 列表、详情与写入结果共用安全的列投影，避免把密码加载到响应对象。
PUBLIC_COLUMNS = (
    Connection.id, Connection.conn_name.label('connName'), Connection.db_type.label('dbType'),
    Connection.host, Connection.port, Connection.database_name.label('databaseName'), Connection.username,
    (Connection.password_ciphertext.is_not(None) |
     (Connection.password.is_not(None) & (Connection.password != ''))).label('hasPassword'),
    Connection.extra_params.label('extraParams'), Connection.updated_at.label('updatedAt'),
)


def public_record(row):
    if row is None:
        raise HTTPException(404, '数据库连接不存在或已删除')
    return {**row, 'updatedAt': row['updatedAt'].replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')}


@contextmanager
def operation(db: Session, failure: str):
    try:
        yield
    except SQLAlchemyError as exc:
        db.rollback()
        cause = getattr(exc, 'orig', None)
        if getattr(getattr(cause, 'diag', None), 'constraint_name', None) == 'uk_env_conn_name':
            message = '连接名称已存在'
            raise HTTPException(400, {'code': 'DUPLICATE_CONNECTION_NAME', 'message': message,
                                      'fields': {'connName': message}}) from None
        if getattr(cause, 'pgcode', None) == '23503':
            raise HTTPException(404, '环境不存在或已删除') from None
        raise HTTPException(500, failure) from None


def require_env(db: Session, env_id: int):
    if db.scalar(select(WorkspaceEnvironment.id).where(WorkspaceEnvironment.id == env_id)) is None:
        raise HTTPException(404, '环境不存在或已删除')


def list_connections(db: Session, env_id: int):
    with operation(db, '加载数据库连接失败，请重试'):
        require_env(db, env_id)
        query = (select(*PUBLIC_COLUMNS).where(Connection.env_id == env_id)
                 .order_by(Connection.updated_at.desc(), Connection.id.desc()))
        return [public_record(row) for row in db.execute(query).mappings()]


def save(db: Session, env_id: int, body: ConnectionWrite, user_id: str, record_id: int | None = None):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    values = dict(conn_name=body.connName, db_type=body.dbType, host=body.host, port=body.port,
                  database_name=body.databaseName, username=body.username, extra_params=body.extraParams,
                  updated_by=user_id, updated_at=now)
    if body.password:
        values.update(password=None, password_ciphertext=password_for_storage(body.password))
    with operation(db, '保存失败，请重试'):
        if record_id is None:
            require_env(db, env_id)
            statement = insert(Connection).values(env_id=env_id, created_by=user_id, created_at=now, **values)
        else:
            # 留空时不写 password 列，避免并发修改覆盖最新凭据。
            statement = update(Connection).where(Connection.env_id == env_id, Connection.id == record_id).values(**values)
        result = public_record(db.execute(statement.returning(*PUBLIC_COLUMNS)).mappings().one_or_none())
        db.commit()
        return result


def remove(db: Session, env_id: int, record_id: int):
    with operation(db, '删除失败，请重试'):
        statement = delete(Connection).where(Connection.env_id == env_id, Connection.id == record_id)
        if db.scalar(statement.returning(Connection.id)) is None:
            raise HTTPException(404, '数据库连接不存在或已删除')
        db.commit()


def test_password(db: Session, env_id: int, body: ConnectionTest) -> str:
    """仅在编辑已有连接且目标和账号未改变时复用密码，新增表单只使用输入值。"""
    with operation(db, '读取连接配置失败，请重试'):
        if body.id is None:
            require_env(db, env_id)
            return body.password.get_secret_value() if body.password else ''
        row = db.execute(select(Connection.db_type, Connection.host, Connection.port, Connection.username,
                                Connection.password_ciphertext, Connection.password)
                         .where(Connection.env_id == env_id, Connection.id == body.id)).one_or_none()
        if row is None:
            raise HTTPException(404, '数据库连接不存在或已删除')
        if body.password:
            return body.password.get_secret_value()
        if (row.db_type, row.host, row.port, row.username) == (body.dbType, body.host, body.port, body.username):
            return password_for_connection(row.password_ciphertext, row.password)
        return ''

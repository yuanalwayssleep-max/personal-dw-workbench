"""服务器配置管理。"""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import BusinessError
from app.core.config import settings
from app.modules.server.models import ExecutionServer
from app.modules.server.repository import ServerRepository, lock_configuration
from app.core.credentials import CredentialError, decrypt, encryption


def field_error(field, message):
    raise BusinessError(400, 40001, message, fields={field: message})


def timestamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')


class ServerConfigService:
    def __init__(self, config=None):
        self.repo = ServerRepository()
        self.config = config or settings

    def get(self, db, record_id):
        row = self.repo.get(db, record_id)
        if row is None:
            raise HTTPException(404, '服务器不存在')
        return row

    def serialize(self, row):
        common = dict(id=row.id, name=row.name, status=row.status, remark=row.remark,
            createdBy=row.created_by, updatedBy=row.updated_by,
            createdAt=timestamp(row.created_at), updatedAt=timestamp(row.updated_at))
        return common | dict(cloudProvider=row.cloud_provider, host=row.host, port=row.port, account=row.account,
                             hasCredential=bool(row.credential))

    def detail(self, db, record_id):
        row = self.get(db, record_id)
        return self.serialize(row)

    def reveal_credential(self, db, record_id):
        server = self.get(db, record_id)
        try:
            return decrypt(self.config, server.credential)
        except (CredentialError, UnicodeDecodeError) as exc:
            raise HTTPException(503, '连接密钥无法解密，请检查服务器加密配置') from exc

    def list(self, db, keyword, status, page, page_size):
        rows, total = self.repo.list(db, keyword, status, page, page_size)
        return dict(items=[self.serialize(row) for row in rows],
                    total=total, page=page, pageSize=page_size)

    def options(self, db):
        return [dict(id=row.id, name=row.name, host=row.host, port=row.port) for row in self.repo.options(db)]

    def save(self, db, payload, actor, record_id=None):
        lock_configuration(db)
        row = self.get(db, record_id) if record_id is not None else ExecutionServer()
        duplicate = select(ExecutionServer.id).where(ExecutionServer.name == payload.name)
        if record_id is not None:
            duplicate = duplicate.where(ExecutionServer.id != record_id)
        if db.scalar(duplicate) is not None:
            field_error('name', '名称已存在')
        now = datetime.utcnow()
        values = payload.model_dump(exclude={'credential'})
        # 旧客户端不传云服务商时保留现值，显式传 null 才清空。
        if 'cloud_provider' not in payload.model_fields_set:
            values.pop('cloud_provider')
        credential = payload.credential.get_secret_value() if payload.credential else ''
        if credential.strip():
            try:
                row.credential = encryption(self.config).encrypt(credential.encode()).decode()
            except CredentialError as exc:
                raise HTTPException(503, str(exc)) from exc
        for key, value in values.items():
            setattr(row, key, value)
        if record_id is None:
            row.created_by = actor.id
        row.updated_by, row.updated_at = actor.id, now
        db.add(row)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            constraint = getattr(getattr(exc.orig, 'diag', None), 'constraint_name', '')
            if constraint == 'uk_sandbox_server_name':
                field_error('name', '名称已存在')
            raise
        return self.detail(db, row.id)

    def status(self, db, record_id, status, actor):
        lock_configuration(db)
        row = self.get(db, record_id)
        row.status, row.updated_by, row.updated_at = status, actor.id, datetime.utcnow()
        db.commit()
        return self.detail(db, record_id)

    def remove(self, db, record_id):
        lock_configuration(db)
        row = db.get(ExecutionServer, record_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, '服务器不存在')
        db.delete(row)
        db.commit()

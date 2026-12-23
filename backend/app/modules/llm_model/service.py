"""模型配置写入和测试结算。网络请求期间不持有数据库事务。"""
from dataclasses import dataclass
from datetime import datetime, timezone

from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.credentials import CredentialError, decrypt, encryption
from app.core.database import commit_on_success
from app.core.exceptions import BusinessError
from .models import ModelConfig
from .repository import get_model
from .schemas import ModelCreate, ModelEdit, ProbeResult


def _encrypt(key: SecretStr) -> str:
    try:
        return encryption(settings).encrypt(key.get_secret_value().encode()).decode()
    except CredentialError:
        raise BusinessError(503, 'CREDENTIAL_ERROR', '无法加密 API Key，请检查服务端加密配置') from None


def create(db: Session, body: ModelCreate) -> int:
    with commit_on_success(db):
        row = ModelConfig(**body.model_dump(exclude={'api_key'}), api_key_ciphertext=_encrypt(body.api_key))
        db.add(row)
        db.flush()
        return row.id


def update(db: Session, record_id: int, body: ModelEdit) -> None:
    with commit_on_success(db):
        row = get_model(db, record_id, lock=True)
        if row.base_url != body.base_url and body.api_key is None:
            raise BusinessError.validation({'api_key': '修改服务地址时必须重新填写 API Key'})
        if body.api_key is not None or row.base_url != body.base_url or row.model_name != body.model_name:
            row.status, row.last_test_at, row.last_test_error = 'untested', None, None
        if body.api_key is not None:
            row.api_key_ciphertext = _encrypt(body.api_key)
        row.model_name, row.base_url = body.model_name, body.base_url
        row.provider, row.remark = body.provider, body.remark


def delete(db: Session, record_id: int) -> None:
    with commit_on_success(db):
        db.delete(get_model(db, record_id, lock=True))


@dataclass(frozen=True)
class ProbeTarget:
    id: int
    updated_at: datetime
    base_url: str
    model_name: str
    key: SecretStr


def prepare_probe(db: Session, record_id: int) -> ProbeTarget:
    with commit_on_success(db):
        row = get_model(db, record_id)
        try:
            key = SecretStr(decrypt(settings, row.api_key_ciphertext))
        except CredentialError:
            raise BusinessError(503, 'CREDENTIAL_ERROR', '无法解密 API Key，请检查服务端加密配置') from None
        return ProbeTarget(row.id, row.updated_at, row.base_url, row.model_name, key)


def save_result(db: Session, target: ProbeTarget, error: str | None, duration_ms: int) -> ProbeResult:
    with commit_on_success(db):
        row = get_model(db, target.id, lock=True)
        # 编辑和其他测试都会更新审计时间，迟到的结果不能覆盖已提交的记录。
        if row.updated_at != target.updated_at:
            raise BusinessError(409, 'MODEL_CHANGED', '模型配置或测试结果已更新，请刷新后重试')
        row.status = 'unavailable' if error else 'available'
        row.last_test_at = datetime.now(timezone.utc)
        row.last_test_error = error
        db.flush()
        db.refresh(row, ['updated_at'])
        return ProbeResult(id=row.id, status=row.status, last_test_at=row.last_test_at, last_test_error=error,
                           updated_at=row.updated_at, duration_ms=duration_ms)

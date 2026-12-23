from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessError
from .models import ModelConfig
from .schemas import ModelRow, Status


def list_models(db: Session, page: int, size: int, name: str, provider: str, status: Status | None) -> dict:
    filters = []
    if name.strip():
        filters.append(ModelConfig.model_name.icontains(name.strip(), autoescape=True))
    if provider.strip():
        filters.append(ModelConfig.provider.icontains(provider.strip(), autoescape=True))
    if status:
        filters.append(ModelConfig.status == status)
    total = db.scalar(select(func.count()).select_from(ModelConfig).where(*filters))
    # 响应字段同时作为 SQL 投影，不从数据库加载密钥。
    columns = [getattr(ModelConfig, field) for field in ModelRow.model_fields]
    stmt = (select(*columns).where(*filters).order_by(ModelConfig.created_at.desc(), ModelConfig.id.desc())
            .offset((page - 1) * size).limit(size))
    return {'total': total, 'records': [ModelRow.model_validate(row) for row in db.execute(stmt).mappings()]}


def get_model(db: Session, record_id: int, *, lock: bool = False) -> ModelConfig:
    stmt = select(ModelConfig).where(ModelConfig.id == record_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(stmt)
    if row is None:
        raise BusinessError(404, 'MODEL_NOT_FOUND', '模型配置不存在或已删除')
    return row

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.response import ok
from . import connectivity, repository, service
from .schemas import ModelCreate, ModelEdit, Status

router = APIRouter(prefix='/setting/model', tags=['模型管理'])
RecordId = Annotated[int, Path(alias='id', ge=1, le=2147483647)]
Database = Annotated[Session, Depends(get_db)]


@router.get('/list')
def list_models(db: Database, page_no: int = Query(1, alias='pageNo', ge=1, le=2147483647),
                page_size: int = Query(20, alias='pageSize', ge=1, le=100),
                model_name: str = Query('', max_length=128, pattern=r'^[^\x00]*$'),
                provider: str = Query('', max_length=128, pattern=r'^[^\x00]*$'),
                status: Status | None = None) -> dict:
    return ok(repository.list_models(db, page_no, page_size, model_name, provider, status))


@router.post('', status_code=201)
def create_model(db: Database, body: ModelCreate) -> dict:
    return ok({'id': service.create(db, body)}, '保存成功')


@router.put('/{id}')
def update_model(db: Database, record_id: RecordId, body: ModelEdit) -> dict:
    service.update(db, record_id, body)
    return ok(True, '保存成功')


@router.delete('/{id}')
def delete_model(db: Database, record_id: RecordId) -> dict:
    service.delete(db, record_id)
    return ok(True, '删除成功')


@router.post('/{id}/test')
async def test_model(db: Database, record_id: RecordId) -> dict:
    target = await run_in_threadpool(service.prepare_probe, db, record_id)
    error, duration = await connectivity.probe(target.base_url, target.model_name, target.key)
    result = await run_in_threadpool(service.save_result, db, target, error, duration)
    return ok(result, error or '模型调用成功')

"""系统设置下的提示词列表、分类选项与增删改接口。"""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.core.response import ok
from app.modules.prompt.schemas import PromptSort, PromptWrite
from app.modules.prompt.service import PromptService, categories, invalid

router = APIRouter(prefix='/setting/prompt', tags=['提示词管理'])
service = PromptService()
RecordId = Annotated[int, Path(alias='id', ge=1, le=9223372036854775807)]


@router.get('/list')
def list_prompts(page_no: int = Query(1, alias='pageNo', ge=1, le=2147483647),
                 page_size: int = Query(20, alias='pageSize', ge=1, le=100),
                 sort: PromptSort = 'created_desc', db: Session = Depends(get_db)):
    return ok(service.list(db, page_no, page_size, sort))


@router.get('/category')
def category_options(level: int = Query(ge=1, le=2),
                     parent_id: str | None = Query(None, alias='parentId', max_length=64)):
    parent = (parent_id or '').strip()
    if level == 2 and not parent:
        invalid('parentId', '请选择一级分类')
    options = categories(parent if level == 2 else None)
    return ok({'options': [{'id': key, 'name': name} for key, name in options.items()]})


@router.post('', status_code=201)
def create_prompt(body: PromptWrite, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    return ok(service.create(db, body, user_id), '保存成功')


@router.put('/{id}')
def update_prompt(record_id: RecordId, body: PromptWrite, db: Session = Depends(get_db)):
    service.update(db, record_id, body)
    return ok(True, '保存成功')


@router.delete('/{id}')
def delete_prompt(record_id: RecordId, db: Session = Depends(get_db)):
    service.delete(db, record_id)
    return ok(True, '删除成功')

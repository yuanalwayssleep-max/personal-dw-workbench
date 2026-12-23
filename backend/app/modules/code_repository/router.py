"""代码仓库知识库管理接口，沿用全局登录校验与响应包装。"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.response import ok
from app.modules.code_repository.schemas import CodeRepoCreate, CodeRepoEdit, CodeRepoRead
from app.modules.code_repository.service import CodeRepoService

router = APIRouter(prefix='/code-repo', tags=['code-repo'])
service = CodeRepoService()


@router.get('')
def list_repos(keyword: str | None = None, page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    rows, total = service.list(db, keyword, page, size)
    return ok({'list': [CodeRepoRead.model_validate(row).model_dump(by_alias=True) for row in rows], 'total': total})


@router.get('/options')
def repo_options(db: Session = Depends(get_db)):
    return ok({'items': service.options(db)})


@router.post('')
def create_repo(body: CodeRepoCreate, db: Session = Depends(get_db)):
    return ok(CodeRepoRead.model_validate(service.create(db, body)).model_dump(by_alias=True))


@router.put('/{repo_id}')
def edit_repo(repo_id: int, body: CodeRepoEdit, db: Session = Depends(get_db)):
    return ok(CodeRepoRead.model_validate(service.edit(db, repo_id, body)).model_dump(by_alias=True))


@router.post('/{repo_id}/sync', status_code=202)
def sync_repo(repo_id: int, request: Request, db: Session = Depends(get_db)):
    manager = getattr(request.app.state, 'code_repo_sync', None)
    if manager is None:
        raise HTTPException(503, '仓库同步服务尚未就绪')
    return ok(manager.start(db, repo_id))


@router.delete('/{repo_id}', status_code=204)
def delete_repo(repo_id: int, db: Session = Depends(get_db)):
    service.remove(db, repo_id)
    return Response(status_code=204)

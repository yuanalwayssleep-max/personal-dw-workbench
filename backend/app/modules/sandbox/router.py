"""登录用户管理自己的沙箱，管理员可维护全部项目。"""
from typing import Annotated

from fastapi import APIRouter, Request, BackgroundTasks, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import ok
from app.modules.auth.router import require_user
from app.modules.sandbox import service
from app.modules.sandbox.schemas import ImageSelection, SandboxConfig, Status

router = APIRouter(prefix='/env/sandboxes', tags=['沙箱管理'])
SandboxId = Annotated[int, Path(gt=0, le=2**63-1)]
Database = Annotated[Session, Depends(get_db)]


def actor(request: Request, user=Depends(require_user)):
    access = getattr(request.state, 'access', None)
    return service.Actor(str(user.id), access.allows('sandbox.all') if access else user.role == 'admin')


User = Annotated[service.Actor, Depends(actor)]


@router.get('')
def listing(db: Database, user: User, keyword: str = Query('', max_length=128),
            serverId: int | None = Query(None, gt=0, le=2**63-1), status: Status | None = None,
            page: int = Query(1, ge=1, le=2147483647), pageSize: int = Query(20, ge=1, le=100)):
    return ok(service.listing(db, user, keyword, serverId, status, page, pageSize))


@router.post('/preview')
def preview(body: ImageSelection | SandboxConfig, db: Database, user: User, id: int | None = Query(None, gt=0, le=2**63-1)):
    return ok(service.preview(db, user, body, id))


@router.post('', status_code=201)
async def create(body: ImageSelection | SandboxConfig, db: Database, user: User):
    return ok(await service.save(db, user, body))


@router.get('/{id}')
def detail(id: SandboxId, db: Database, user: User):
    return ok(service.detail(db, user, id))


@router.put('/{id}')
async def edit(id: SandboxId, body: SandboxConfig, db: Database, user: User):
    return ok(await service.save(db, user, body, id))


@router.post('/{id}/start', status_code=202)
async def start(id: SandboxId, db: Database, user: User, tasks: BackgroundTasks):
    return ok(await service.operate(db, user, id, 'start', tasks))


@router.post('/{id}/stop', status_code=202)
async def stop(id: SandboxId, db: Database, user: User, tasks: BackgroundTasks):
    return ok(await service.operate(db, user, id, 'stop', tasks))


@router.post('/{id}/refresh')
async def refresh(id: SandboxId, db: Database, user: User):
    return ok(await service.operate(db, user, id, 'refresh'))


@router.get('/{id}/services')
async def services(id: SandboxId, db: Database, user: User):
    return ok(await service.operate(db, user, id, 'services'))


@router.delete('/{id}')
async def delete(id: SandboxId, db: Database, user: User, stopRunning: bool = False):
    await service.operate(db, user, id, 'destroy' if stopRunning else 'delete')
    return ok(None)

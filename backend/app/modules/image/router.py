"""环境管理下的 Docker 镜像拉取、清单及层明细。"""
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.response import ok
from app.modules.auth.router import require_user
from app.modules.image import delete as docker_image_delete
from app.modules.image import pull_tasks as docker_pull_tasks
from app.modules.image.schemas import PRESETS, ImageBuildRequest, PullRequest, invalid_message
from app.modules.image import build
from app.modules.image import service
from app.modules.image import catalog, sync
from app.infrastructure.docker.client import DockerError

router = APIRouter(prefix='/env/docker-image', tags=['Docker 镜像管理'])
catalog_router = APIRouter(prefix='/docker/image', tags=['Docker 镜像管理'])
PageNo = Annotated[int, Query(alias='pageNo', ge=1, le=2147483647)]
PageSize = Annotated[int, Query(alias='pageSize', ge=1, le=200)]


@catalog_router.get('/list')
def list_images(page_no: PageNo = 1, page_size: PageSize = 20,
                server_id: int | None = Query(None, alias='serverId', gt=0, le=2**63 - 1),
                image_name: str = Query('', alias='imageName', description='镜像拉取预设的 key，留空查询全部',
                                        json_schema_extra={'enum': ['', *PRESETS]}),
                keyword: str = Query('', max_length=512, pattern=r'^[^\x00]*$'), db: Session = Depends(get_db)):
    key = image_name.strip()
    if key and key not in PRESETS:
        return {'code': 40001, 'message': '请选择有效的预设镜像', 'data': None}
    name = tag = None
    if key:
        preset = PRESETS[key]
        name, version = preset.image.rsplit('/', 1)[-1].rsplit(':', 1)
        if preset.match_tag:
            tag = version
    return ok(catalog.list_images(db, server_id, keyword.strip(), page_no, page_size, name, tag))


@catalog_router.post('/sync')
async def sync_images(server_id: int = Body(embed=True, alias="serverId", gt=0, le=2**63 - 1, strict=True),
                      db: Session = Depends(get_db)):
    try:
        count = await sync.refresh_catalog(db, server_id)
    except DockerError as exc:
        raise HTTPException(400, str(exc)) from None
    return ok({"serverId": server_id, "count": count})


@catalog_router.get('/layer-detail')
def layer_detail(image_id: str = Query(alias='imageId', min_length=1, max_length=128, pattern=r'^[^\x00]*$'),
                 page_no: PageNo = 1, page_size: PageSize = 20, db: Session = Depends(get_db)):
    if not image_id.strip():
        return {'code': 40001, 'message': '镜像 ID 不能为空', 'data': None}
    result = catalog.layers(db, image_id.strip(), page_no, page_size)
    if result is None:
        return {'code': 40401, 'message': '该镜像不存在或已被删除，请刷新列表后重试', 'data': None}
    return ok(result)


def delete_error(status: int, message: str):
    return JSONResponse(status_code=status, content={'code': status * 100 + 1, 'message': message, 'data': None})


@catalog_router.delete('/{id}')
async def delete_image(record_id: int = Path(alias='id', gt=0, le=2**63 - 1, description='镜像清单行 id'),
                       image_id: str = Query(alias='imageId', pattern=r'^sha256:[0-9a-f]{64}$',
                                             description='同一行的完整 Docker 镜像 ID'),
                       db: Session = Depends(get_db)):
    try:
        await docker_image_delete.remove(db, record_id, image_id)
    except HTTPException as exc:
        return delete_error(exc.status_code, exc.detail)
    return ok(None, '镜像删除成功')


@router.get('/presets')
def presets():
    return ok({'presets': [dict(key=key, label=preset.label) for key, preset in PRESETS.items()]})


@router.post('/build/preview')
def preview_build(body: ImageBuildRequest, db: Session = Depends(get_db)):
    _, _, recipe = build.prepare(db, body)
    return ok({'dockerfile': recipe})


@router.post('/build', status_code=201)
async def build_image(body: ImageBuildRequest, db: Session = Depends(get_db)):
    return ok(await build.build_image(db, body))


@router.post('/pull', status_code=202)
async def pull(body: PullRequest, request: Request, response: Response,
               actor=Depends(require_user), db: Session = Depends(get_db)):
    result = await run_in_threadpool(docker_pull_tasks.submit, db, body, actor.id)
    if not result['success']:
        response.status_code = 200
    else:
        worker = getattr(request.app.state, 'docker_pulls', None)
        if worker:
            worker.wake.set()
    return ok(result)


@router.get('/pull-tasks')
def pull_tasks(page_no: PageNo = 1, page_size: PageSize = 20,
               server_id: int | None = Query(None, alias='serverId', gt=0, le=2**63 - 1),
               status: Literal['queued', 'running', 'success', 'partial_failed', 'failed'] | None = None,
               active_only: bool = Query(False, alias='activeOnly'), db: Session = Depends(get_db)):
    return ok(docker_pull_tasks.list_tasks(db, server_id, status, active_only, page_no, page_size))


@router.get('/pull-tasks/{taskId}')
def pull_detail(task_id: int = Path(alias='taskId', gt=0, le=2**63 - 1), db: Session = Depends(get_db)):
    return ok(docker_pull_tasks.detail(db, task_id))


def validation_error(errors):
    return JSONResponse(content=ok(service.rejected(invalid_message(errors))))


def delete_validation_error(errors):
    field = errors[0]['loc'][-1]
    return delete_error(400, '镜像记录编号无效' if field == 'id' else '请传入完整的镜像 ID')


def catalog_validation_error(errors):
    messages = {'imageId': '镜像 ID 不能为空且长度不能超过 128', 'pageNo': '页码必须为正整数',
                'pageSize': '每页条数应为 1 到 200', 'serverId': '服务器编号无效'}
    message = messages.get(errors[0]['loc'][-1], '查询参数错误')
    return JSONResponse(content={'code': 40001, 'message': message, 'data': None})

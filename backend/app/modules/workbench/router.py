"""开发工作台：登录用户只能访问自己的任务，复用已登记仓库与凭据。"""
import asyncio
from typing import Annotated

from fastapi.responses import StreamingResponse
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, Path
from urllib.parse import quote
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.error_handlers import form_response, validation_list
from app.core.database import get_db
from app.core.dependencies import get_current_user_id
from app.core.response import ok
from app.modules.code_repository.models import CodeRepo
from app.modules.project.models import WorkspaceProject
from app.modules.project.scope import require_project
from app.modules.server.models import ExecutionServer
from app.modules.workbench.schemas import (
    AnalysisStep, DevelopmentCreate, DevelopmentDeployment, DevelopmentPrompts, DevelopmentRun, DevelopmentServerUpdate,
)
from app.modules.workbench.flow_context import resolve_context
from app.modules.workbench.execution_stream import execution_stream
from app.modules.workbench.service import DevelopmentWorkbench
from app.modules.prompt.service import workbench_defaults

router = APIRouter(prefix='/development/tasks', tags=['开发工作台'])
User = Annotated[str, Depends(get_current_user_id)]


async def service(request: Request):
    # 首次使用时初始化工作区。
    state = request.app.state
    if getattr(state, 'development', None) is None:
        if not hasattr(state, 'development_lock'):
            state.development_lock = asyncio.Lock()
        async with state.development_lock:
            if getattr(state, 'development', None) is None:
                state.development = await run_in_threadpool(
                    DevelopmentWorkbench, orchestrator=getattr(state, 'orchestrator_agent', None))
    return state.development


def prompt_defaults(db: Session = Depends(get_db)):
    # 每个请求只查一次，任务详情与本轮执行使用同一份默认值。
    return workbench_defaults(db)


def require_deploy(request: Request):
    access = getattr(request.state, 'access', None)
    if access is not None and not access.allows('workbench.deploy'):
        raise HTTPException(403, '没有发布权限')


Service = Annotated[DevelopmentWorkbench, Depends(service)]
PromptDefaults = Annotated[dict[str, str], Depends(prompt_defaults)]


def server_name(db: Session, server_id: int) -> str:
    # 持有共享行锁直到卡片写入，避免校验后、保存前服务器被删除或改名。
    row = db.execute(select(ExecutionServer.name, ExecutionServer.host)
                     .where(ExecutionServer.id == server_id).with_for_update(read=True)).one_or_none()
    if row is None:
        message = '所选服务器已不存在，请重新选择'
        raise HTTPException(400, {'code': 'SERVER_NOT_FOUND', 'message': message,
                                  'fields': {'dev_server_id': message}})
    return (row.name or '').strip() or row.host


async def add_server_state(db: Session, items: list[dict]):
    # 只查询本页的服务器 ID，名称始终展示选中时的快照。
    ids = {item['dev_server_id'] for item in items if item['dev_server_id'] is not None}
    existing = await run_in_threadpool(
        lambda: set(db.scalars(select(ExecutionServer.id).where(ExecutionServer.id.in_(ids))))
    ) if ids else set()
    for item in items:
        item['dev_server_exists'] = item['dev_server_id'] in existing


async def task_response(db: Session, task: dict):
    # 操作完成后的响应也会直接替换前端详情，需与 GET 的字段保持一致。
    await add_server_state(db, [task])
    return ok(task)


@router.get('')
async def list_tasks(user: User, tasks: Service, keyword: str = Query('', max_length=128),
                     page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                     db: Session = Depends(get_db)):
    result = await run_in_threadpool(tasks.list, user, keyword.strip(), page, page_size)
    await add_server_state(db, result['items'])
    return ok(result)


def creation_context(db, body):
    if body.project_id:
        require_project(db, body.project_id)
    project = db.get(WorkspaceProject, body.project_id) if body.project_id else None
    if body.project_id and project is None:
        raise HTTPException(400, '项目已不存在，请重新选择')
    snapshot = server_name(db, body.dev_server_id)
    repo = db.get(CodeRepo, body.repo_id)
    if repo is None:
        raise HTTPException(400, '请选择已登记的代码仓库')
    return body, snapshot, repo, project.project_name if project else None


def execution_context(db, task, config):
    return resolve_context(db, task, config, check_only=True)


@router.post('', status_code=201)
async def create_task(request: Request, body: DevelopmentCreate, user: User, tasks: Service, defaults: PromptDefaults,
                      db: Session = Depends(get_db)):
    if body.deployment_target or body.deployment_instructions:
        require_deploy(request)
    body, snapshot, repo, project_name = await run_in_threadpool(creation_context, db, body)
    task = tasks.create(user, body, repo, project_name,
                        dev_server_name=snapshot, defaults=defaults)
    return ok(task | {'dev_server_exists': True})


@router.get('/{task_id}')
async def get_task(task_id: str, user: User, tasks: Service, defaults: PromptDefaults, db: Session = Depends(get_db)):
    task = await run_in_threadpool(tasks.get, user, task_id, defaults=defaults)
    return await task_response(db, task)


@router.put('/{task_id}/dev-server')
async def change_server(task_id: str, body: DevelopmentServerUpdate, user: User, tasks: Service,
                        defaults: PromptDefaults, db: Session = Depends(get_db)):
    await run_in_threadpool(tasks.check_owner, user, task_id)
    snapshot = await run_in_threadpool(server_name, db, body.dev_server_id)
    task = tasks.update_server(user, task_id, body, snapshot, defaults=defaults)
    return ok(task | {'dev_server_exists': True})


@router.get('/{task_id}/analysis/{step}/documents/{number}')
def download_document(task_id: str, step: AnalysisStep, user: User, tasks: Service,
                      number: int = Path(ge=1)):
    filename, content = tasks.document(user, task_id, step, number)
    return Response(content, media_type='text/markdown', headers={
        'Content-Disposition': f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
        'Cache-Control': 'no-store',
    })


@router.post('/{task_id}/run')
async def run_stage(request: Request, task_id: str, body: DevelopmentRun, user: User, tasks: Service,
                    defaults: PromptDefaults, db: Session = Depends(get_db)):
    if body.stage == 'release':
        require_deploy(request)

    async def credential(task):
        return await run_in_threadpool(execution_context, db, task, tasks.config)

    task = await tasks.run(user, task_id, body, defaults=defaults, credential=credential)
    return await task_response(db, task)


@router.put('/{task_id}/deployment', dependencies=[Depends(require_deploy)])
async def configure_deployment(task_id: str, body: DevelopmentDeployment, user: User, tasks: Service,
                               defaults: PromptDefaults, db: Session = Depends(get_db)):
    return await task_response(db, tasks.deployment(user, task_id, body, defaults=defaults))


@router.put('/{task_id}/prompts')
async def configure_prompts(task_id: str, body: DevelopmentPrompts, user: User, tasks: Service,
                            defaults: PromptDefaults, db: Session = Depends(get_db)):
    return await task_response(db, tasks.prompts(user, task_id, body, defaults=defaults))


@router.post('/{task_id}/cancel')
async def cancel_task(task_id: str, user: User, tasks: Service, defaults: PromptDefaults,
                      db: Session = Depends(get_db)):
    return await task_response(db, await tasks.cancel(user, task_id, defaults=defaults))


@router.get('/{task_id}/status')
def execution_status(task_id: str, user: User, tasks: Service, db: Session = Depends(get_db)):
    """仅返回当前轮次的标识和游标。普通日志不递增任务版本。"""
    db.close()  # 查询工作台前归还鉴权连接。
    return ok(tasks.execution_status(user, task_id))


@router.get('/{task_id}/events')
def execution_events(task_id: str, user: User, tasks: Service, db: Session = Depends(get_db),
                     node: str = Query(min_length=1, max_length=64),
                     attempt: int = Query(ge=1, le=2147483647),
                     after_id: int = Query(0, alias='afterId', ge=0, le=9223372036854775807),
                     limit: int = Query(100, ge=1, le=500)):
    db.close()
    return ok(tasks.execution_events(user, task_id, node, attempt, after_id, limit))


@router.get('/{task_id}/events/stream', response_class=StreamingResponse)
async def stream_execution_events(task_id: str, user: User, tasks: Service,
                                  node: str = Query(min_length=1, max_length=64),
                                  attempt: int = Query(ge=1, le=2147483647),
                                  revision: int = Query(ge=0),
                                  after_id: int = Query(0, alias='afterId', ge=0, le=9223372036854775807),
                                  db: Session = Depends(get_db)):
    """仅订阅当前用户的执行轮次。先检查归属，避免已发送 200 后才发现越权。"""
    await run_in_threadpool(db.close)  # 释放 require_user 打开的只读事务，长连接不占用认证连接池。
    await run_in_threadpool(tasks.check_execution_attempt, user, task_id, node, attempt)
    return StreamingResponse(
        execution_stream(tasks, user, task_id, node, attempt, after_id, revision),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-store, no-transform', 'X-Accel-Buffering': 'no'},
    )


def validation_error(errors):
    if any(item['loc'] == ('body', 'dev_server_id') for item in errors):
        return form_response({'dev_server_id': '请选择开发服务器'})
    return validation_list(errors)
